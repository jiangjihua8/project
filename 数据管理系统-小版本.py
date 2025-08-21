#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据集版本管理系统 - 修复版
修复保存问题，添加头部保存按钮
"""

import os
import json
import shutil
import webbrowser
import threading
import time
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional
from flask import Flask, request, jsonify, render_template_string
from flask_cors import CORS


class DatasetVersionManager:
    def __init__(self, base_dir: str = "/home/q/jjh/work/database"):
        """
        初始化数据集版本管理器

        Args:
            base_dir: 基础目录路径，存放所有版本
        """
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

        # 编辑会话管理
        self.current_edit_version = None
        self.edit_session_active = False

        # 缓冲版本管理
        self.buffer_version = None
        self.buffer_base_version = None
        self.buffer_changes = {}  # 记录修改的内容
        self.buffer_active = False

    # ==================== 缓冲版本管理 ====================

    def create_buffer_version(self, base_version: str) -> Dict:
        """创建缓冲版本"""
        if base_version not in self.get_all_versions():
            return {"success": False, "error": "基础版本不存在"}

        if self.buffer_active:
            return {"success": False, "error": "已有活跃的缓冲版本"}

        try:
            # 生成缓冲版本名（使用特殊前缀以区分）
            timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
            buffer_id = str(uuid.uuid4())[:8]
            self.buffer_version = f"buffer_{timestamp}_{buffer_id}"
            self.buffer_base_version = base_version

            # 创建缓冲目录
            buffer_dir = self.base_dir / self.buffer_version
            base_dir = self.base_dir / base_version
            shutil.copytree(base_dir, buffer_dir)

            self.buffer_active = True
            self.buffer_changes = {}

            return {
                "success": True,
                "buffer_version": self.buffer_version,
                "base_version": base_version,
                "message": f"缓冲版本已创建: {self.buffer_version}"
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def save_buffer_version(self, final_version_name: Optional[str] = None) -> Dict:
        """保存缓冲版本为正式版本"""
        if not self.buffer_active or not self.buffer_version:
            return {"success": False, "error": "没有活跃的缓冲版本"}

        try:
            buffer_dir = self.base_dir / self.buffer_version

            # 检查缓冲目录是否存在
            if not buffer_dir.exists():
                return {"success": False, "error": "缓冲目录不存在"}

            # 始终使用纯数字时间戳格式
            timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
            new_version = timestamp

            new_version_dir = self.base_dir / new_version

            # 处理版本名冲突 - 使用纯数字
            counter = 1
            while new_version_dir.exists():
                new_version = f"{timestamp}{counter:02d}"  # 202508211545131, 202508211545132...
                new_version_dir = self.base_dir / new_version
                counter += 1

            # 复制缓冲目录内容到新版本目录（而不是重命名）
            shutil.copytree(buffer_dir, new_version_dir)

            # 关键：删除原缓冲目录
            shutil.rmtree(buffer_dir)

            # 清理缓冲状态
            old_buffer = self.buffer_version
            change_count = len(self.buffer_changes)

            self.buffer_version = None
            self.buffer_base_version = None
            self.buffer_active = False
            self.buffer_changes = {}

            return {
                "success": True,
                "new_version": str(new_version),  # 确保返回的是纯数字字符串
                "old_buffer": old_buffer,
                "change_count": change_count,
                "message": f"缓冲版本已保存为正式版本: {new_version}"
            }
        except Exception as e:
            return {"success": False, "error": f"保存失败: {str(e)}"}

    def discard_buffer_version(self) -> Dict:
        """丢弃缓冲版本"""
        if not self.buffer_active or not self.buffer_version:
            return {"success": False, "error": "没有活跃的缓冲版本"}

        try:
            buffer_dir = self.base_dir / self.buffer_version

            # 删除缓冲目录
            if buffer_dir.exists():
                shutil.rmtree(buffer_dir)

            # 清理缓冲状态
            old_buffer = self.buffer_version
            change_count = len(self.buffer_changes)

            self.buffer_version = None
            self.buffer_base_version = None
            self.buffer_active = False
            self.buffer_changes = {}

            return {
                "success": True,
                "discarded_buffer": old_buffer,
                "discarded_changes": change_count,
                "message": f"缓冲版本已丢弃: {old_buffer}"
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_buffer_status(self) -> Dict:
        """获取缓冲版本状态"""
        return {
            "active": self.buffer_active,
            "buffer_version": self.buffer_version,
            "base_version": self.buffer_base_version,
            "change_count": len(self.buffer_changes) if self.buffer_active else 0,
            "changes": self.buffer_changes if self.buffer_active else {}
        }

    # ==================== 记录编辑功能 ====================

    def update_record_in_buffer(self, file_path: str, line_number: int,
                                array_index: Optional[int], new_record: Dict) -> Dict:
        """在缓冲版本中更新记录 - 支持任意格式"""
        if not self.buffer_active:
            return {"success": False, "error": "没有活跃的缓冲版本"}

        try:
            buffer_file = self.base_dir / self.buffer_version / file_path

            # 读取文件内容
            lines = []
            if buffer_file.exists():
                with open(buffer_file, 'r', encoding='utf-8') as f:
                    lines = f.readlines()

            # 确保行数足够
            while len(lines) < line_number:
                lines.append('\n')

            # 处理指定行
            target_line_index = line_number - 1
            if target_line_index >= len(lines):
                return {"success": False, "error": "行号超出文件范围"}

            # 无论原格式如何，直接替换为新记录
            lines[target_line_index] = json.dumps(new_record, ensure_ascii=False) + '\n'

            # 写回文件
            buffer_file.parent.mkdir(parents=True, exist_ok=True)
            with open(buffer_file, 'w', encoding='utf-8') as f:
                f.writelines(lines)

            # 记录变更
            change_key = f"{file_path}:{line_number}"
            if array_index is not None:
                change_key += f"[{array_index}]"

            self.buffer_changes[change_key] = {
                "action": "update",
                "file_path": file_path,
                "line_number": line_number,
                "array_index": array_index,
                "new_data": new_record,
                "timestamp": datetime.now().isoformat()
            }

            return {"success": True, "message": "记录更新成功"}

        except Exception as e:
            return {"success": False, "error": str(e)}

    def delete_record_in_buffer(self, file_path: str, line_number: int,
                                array_index: Optional[int] = None) -> Dict:
        """在缓冲版本中删除记录 - 支持任意格式"""
        if not self.buffer_active:
            return {"success": False, "error": "没有活跃的缓冲版本"}

        try:
            buffer_file = self.base_dir / self.buffer_version / file_path

            if not buffer_file.exists():
                return {"success": False, "error": "文件不存在"}

            # 读取文件内容
            lines = []
            with open(buffer_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            target_line_index = line_number - 1
            if target_line_index >= len(lines):
                return {"success": False, "error": "行号超出文件范围"}

            # 无论原格式如何，直接清空该行
            lines[target_line_index] = '\n'

            # 写回文件
            with open(buffer_file, 'w', encoding='utf-8') as f:
                f.writelines(lines)

            # 记录变更
            change_key = f"{file_path}:{line_number}"
            if array_index is not None:
                change_key += f"[{array_index}]"

            self.buffer_changes[change_key] = {
                "action": "delete",
                "file_path": file_path,
                "line_number": line_number,
                "array_index": array_index,
                "timestamp": datetime.now().isoformat()
            }

            return {"success": True, "message": "记录删除成功"}

        except Exception as e:
            return {"success": False, "error": str(e)}

    # ==================== 原有功能保持不变 ====================

    def start_edit_session(self, base_version: str) -> Dict:
        """开始编辑会话，立即创建新版本"""
        if base_version not in self.get_all_versions():
            return {"success": False, "error": "基础版本不存在"}

        try:
            # 立即创建新版本
            new_version = self.create_new_version(base_version)
            self.current_edit_version = new_version
            self.edit_session_active = True

            return {
                "success": True,
                "new_version": new_version,
                "message": f"编辑会话已开始，创建新版本: {new_version}"
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def end_edit_session(self) -> Dict:
        """结束编辑会话"""
        if not self.edit_session_active:
            return {"success": False, "error": "没有活跃的编辑会话"}

        completed_version = self.current_edit_version
        self.current_edit_version = None
        self.edit_session_active = False

        return {
            "success": True,
            "completed_version": completed_version,
            "message": f"编辑会话已结束，版本 {completed_version} 编辑完成"
        }

    def get_edit_session_status(self) -> Dict:
        """获取编辑会话状态"""
        return {
            "active": self.edit_session_active,
            "current_version": self.current_edit_version
        }

    def update_current_version_file(self, file_path: str, records: List[Dict], operation: str = "replace") -> Dict:
        """在当前编辑版本中更新文件"""
        if not self.edit_session_active or not self.current_edit_version:
            return {"success": False, "error": "没有活跃的编辑会话"}

        return self.update_file(self.current_edit_version, file_path, records, operation)

    def get_all_versions(self) -> List[str]:
        """获取所有版本目录（排除缓冲版本）"""
        versions = []
        for item in self.base_dir.iterdir():
            if item.is_dir() and item.name.isdigit():  # 只包含数字格式的正式版本
                versions.append(item.name)
        return sorted(versions, reverse=True)  # 最新的在前

    def get_directory_structure(self, version: str, path: str = "") -> Dict:
        """
        递归获取指定版本的目录结构

        Args:
            version: 版本名
            path: 子路径

        Returns:
            目录结构字典
        """
        version_dir = self.base_dir / version
        if not version_dir.exists():
            return {"error": "版本不存在"}

        target_dir = version_dir / path if path else version_dir

        def build_tree(directory: Path, level: int = 0) -> Dict:
            result = {
                "name": directory.name,
                "path": str(directory.relative_to(version_dir)) if directory != version_dir else "",
                "type": "directory",
                "children": []
            }

            if level < 5:  # 限制递归深度
                try:
                    for item in sorted(directory.iterdir()):
                        if item.is_dir():
                            result["children"].append(build_tree(item, level + 1))
                        elif item.suffix == '.jsonl':
                            # 读取记录数
                            try:
                                with open(item, 'r', encoding='utf-8') as f:
                                    record_count = sum(1 for line in f if line.strip())
                            except:
                                record_count = 0

                            result["children"].append({
                                "name": item.name,
                                "path": str(item.relative_to(version_dir)),
                                "type": "file",
                                "record_count": record_count
                            })
                except PermissionError:
                    pass

            return result

        return build_tree(target_dir)

    def get_file_content(self, version: str, file_path: str) -> Dict:
        """获取JSONL文件内容 - 改进版，支持数组格式"""
        version_dir = self.base_dir / version
        target_file = version_dir / file_path

        if not target_file.exists():
            return {"error": "文件不存在"}

        records = []
        try:
            with open(target_file, 'r', encoding='utf-8') as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
                    if line:
                        try:
                            parsed_data = json.loads(line)

                            # 处理数组格式：[{...}] 或 [{...}, {...}]
                            if isinstance(parsed_data, list):
                                if len(parsed_data) == 0:
                                    records.append({
                                        "line_number": line_num,
                                        "error": "空数组",
                                        "raw": line
                                    })
                                    continue

                                # 如果是数组，处理数组中的每个对象
                                for idx, item in enumerate(parsed_data):
                                    if isinstance(item, dict):
                                        # 验证并清理数据
                                        cleaned_record = {
                                            "input": item.get("input", ""),
                                            "output": item.get("output", [])
                                        }

                                        # 如果有其他字段，也保留
                                        for key, value in item.items():
                                            if key not in ["input", "output"]:
                                                cleaned_record[key] = value

                                        records.append({
                                            "line_number": line_num,
                                            "data": cleaned_record,
                                            "array_index": idx if len(parsed_data) > 1 else None,
                                            "original_format": "array"
                                        })
                                    else:
                                        records.append({
                                            "line_number": line_num,
                                            "error": f"数组中第{idx + 1}个元素不是JSON对象",
                                            "raw": line
                                        })

                            # 处理对象格式：{...}
                            elif isinstance(parsed_data, dict):
                                # 验证并清理数据
                                cleaned_record = {
                                    "input": parsed_data.get("input", ""),
                                    "output": parsed_data.get("output", [])
                                }

                                # 如果有其他字段，也保留
                                for key, value in parsed_data.items():
                                    if key not in ["input", "output"]:
                                        cleaned_record[key] = value

                                records.append({
                                    "line_number": line_num,
                                    "data": cleaned_record,
                                    "original_format": "object"
                                })

                            else:
                                records.append({
                                    "line_number": line_num,
                                    "error": "不是JSON对象或数组",
                                    "raw": line
                                })

                        except json.JSONDecodeError as e:
                            records.append({
                                "line_number": line_num,
                                "error": f"JSON解析错误: {str(e)}",
                                "raw": line
                            })
        except Exception as e:
            return {"error": str(e)}

        return {
            "file_path": file_path,
            "total_records": len([r for r in records if r.get("data") is not None]),
            "total_lines": len(records),
            "records": records
        }

    def create_new_version(self, source_version: Optional[str] = None) -> str:
        """
        创建新版本，复制源版本的所有内容

        Args:
            source_version: 源版本，如果为None则创建空版本

        Returns:
            新版本名称
        """
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        new_version_dir = self.base_dir / timestamp

        if source_version and (self.base_dir / source_version).exists():
            # 复制整个版本目录
            shutil.copytree(self.base_dir / source_version, new_version_dir)
            print(f"基于版本 {source_version} 创建新版本: {timestamp}")
        else:
            # 创建空版本
            new_version_dir.mkdir()
            print(f"创建新的空版本: {timestamp}")

        return timestamp

    def update_file(self, version: str, file_path: str, records: List[Dict],
                    operation: str = "replace") -> Dict:
        """
        更新文件内容 - 改进版，支持数组格式

        Args:
            version: 版本名
            file_path: 文件路径
            records: 记录列表
            operation: 操作类型 (replace/append/modify)

        Returns:
            操作结果字典
        """
        version_dir = self.base_dir / version
        target_file = version_dir / file_path

        # 确保目录存在
        target_file.parent.mkdir(parents=True, exist_ok=True)

        try:
            if operation == "replace":
                # 替换整个文件
                with open(target_file, 'w', encoding='utf-8') as f:
                    for record in records:
                        if isinstance(record, dict) and record:
                            f.write(json.dumps(record, ensure_ascii=False) + '\n')
                        elif isinstance(record, list) and record:
                            f.write(json.dumps(record, ensure_ascii=False) + '\n')

            elif operation == "append":
                # 追加到文件末尾
                with open(target_file, 'a', encoding='utf-8') as f:
                    for record in records:
                        if isinstance(record, dict) and record:
                            f.write(json.dumps(record, ensure_ascii=False) + '\n')
                        elif isinstance(record, list) and record:
                            f.write(json.dumps(record, ensure_ascii=False) + '\n')

            elif operation == "modify":
                # 修改特定行
                existing_lines = []
                if target_file.exists():
                    with open(target_file, 'r', encoding='utf-8') as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                try:
                                    existing_lines.append(json.loads(line))
                                except json.JSONDecodeError:
                                    # 保留无法解析的行
                                    existing_lines.append({"_raw_line": line})
                            else:
                                # 保留空行
                                existing_lines.append(None)

                # 应用修改
                for record in records:
                    if 'line_number' in record and 'data' in record:
                        line_num = record['line_number'] - 1
                        if 0 <= line_num < len(existing_lines):
                            existing_lines[line_num] = record['data']
                        elif line_num >= len(existing_lines):
                            # 扩展列表到指定行数
                            while len(existing_lines) <= line_num:
                                existing_lines.append(None)
                            existing_lines[line_num] = record['data']

                # 写回文件
                with open(target_file, 'w', encoding='utf-8') as f:
                    for line_data in existing_lines:
                        if line_data is None:
                            f.write('\n')  # 空行
                        elif isinstance(line_data, dict) and '_raw_line' in line_data:
                            f.write(line_data['_raw_line'] + '\n')  # 原始无法解析的行
                        elif isinstance(line_data, (dict, list)):
                            f.write(json.dumps(line_data, ensure_ascii=False) + '\n')

            return {"success": True, "message": f"文件 {file_path} 更新成功"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def validate_jsonl_data(self, data: List[Dict]) -> Dict:
        """验证JSONL数据格式 - 支持数组格式"""
        errors = []
        warnings = []

        for i, record in enumerate(data, 1):
            # 支持数组格式
            if isinstance(record, list):
                if len(record) == 0:
                    warnings.append(f"第{i}行: 空数组")
                    continue

                for j, item in enumerate(record):
                    if not isinstance(item, dict):
                        errors.append(f"第{i}行数组中第{j + 1}个元素: 不是有效的JSON对象")
                        continue

                    # 检查必要字段
                    if 'input' not in item:
                        warnings.append(f"第{i}行数组中第{j + 1}个元素: 缺少input字段")
                    elif not isinstance(item['input'], str):
                        warnings.append(f"第{i}行数组中第{j + 1}个元素: input字段应为字符串")

                    if 'output' in item:
                        if not isinstance(item['output'], list):
                            warnings.append(f"第{i}行数组中第{j + 1}个元素: output字段应为数组")
                        else:
                            for k, output in enumerate(item['output']):
                                if not isinstance(output, dict):
                                    warnings.append(f"第{i}行数组中第{j + 1}个元素第{k + 1}个output: 应为对象")
                                elif 'intent' not in output or 'value' not in output:
                                    warnings.append(
                                        f"第{i}行数组中第{j + 1}个元素第{k + 1}个output: 缺少intent或value字段")

            # 支持对象格式
            elif isinstance(record, dict):
                # 检查必要字段
                if 'input' not in record:
                    warnings.append(f"第{i}行: 缺少input字段")
                elif not isinstance(record['input'], str):
                    warnings.append(f"第{i}行: input字段应为字符串")

                if 'output' in record:
                    if not isinstance(record['output'], list):
                        warnings.append(f"第{i}行: output字段应为数组")
                    else:
                        for j, output in enumerate(record['output']):
                            if not isinstance(output, dict):
                                warnings.append(f"第{i}行第{j + 1}个output: 应为对象")
                            elif 'intent' not in output or 'value' not in output:
                                warnings.append(f"第{i}行第{j + 1}个output: 缺少intent或value字段")
            else:
                errors.append(f"第{i}行: 不是有效的JSON对象或数组")

        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings
        }

    def extract_numeric_value(self, value_str: str) -> Optional[float]:
        """
        从字符串中提取数值，支持各种格式
        如：45、4、4°、4%、-10、+10、3.14等
        """
        if not isinstance(value_str, str):
            return None

        # 移除空格
        value_str = value_str.strip()

        # 使用正则表达式匹配数值部分
        # 支持：可选的符号 + 数字 + 可选的小数部分
        pattern = r'^([+-]?)(\d+(?:\.\d+)?)([°%]?)$'
        match = re.match(pattern, value_str)

        if match:
            sign = match.group(1)
            number = match.group(2)
            unit = match.group(3)

            try:
                num_value = float(number)
                if sign == '-':
                    num_value = -num_value
                return num_value
            except ValueError:
                return None

        return None

    def advanced_search(self, input_query: str = "", intent_query: str = "",
                        value_query: str = "", version_selection: str = "latest_3",
                        selected_versions: List[str] = None) -> Dict:
        """
        高级组合搜索功能

        Args:
            input_query: input字段的关键词（可为空）
            intent_query: intent字段的关键词（可为空）
            value_query: value字段的匹配条件（可为空，支持数值匹配）
            version_selection: 版本选择方式 ("all", "latest_n", "selected")
            selected_versions: 当version_selection为"selected"时的指定版本列表

        Returns:
            按版本分组的搜索结果
        """
        all_versions = self.get_all_versions()

        # 确定要搜索的版本
        if version_selection == "all":
            target_versions = all_versions
        elif version_selection.startswith("latest_"):
            n = int(version_selection.split("_")[1])
            target_versions = all_versions[:n]
        elif version_selection == "selected" and selected_versions:
            target_versions = [v for v in selected_versions if v in all_versions]
        else:
            target_versions = all_versions[:3]  # 默认最新3个

        # 提取数值查询条件
        target_numeric_value = None
        if value_query.strip():
            target_numeric_value = self.extract_numeric_value(value_query.strip())

        results_by_version = []

        for version in target_versions:
            version_results = []
            version_dir = self.base_dir / version

            # 递归搜索所有jsonl文件
            for jsonl_file in version_dir.rglob("*.jsonl"):
                try:
                    with open(jsonl_file, 'r', encoding='utf-8') as f:
                        for line_num, line in enumerate(f, 1):
                            line = line.strip()
                            if line:
                                try:
                                    parsed_data = json.loads(line)

                                    # 处理数组格式：[{...}] 或 [{...}, {...}]
                                    if isinstance(parsed_data, list):
                                        for array_idx, item in enumerate(parsed_data):
                                            if isinstance(item, dict):
                                                if self._match_record(item, input_query, intent_query,
                                                                      value_query, target_numeric_value):
                                                    version_results.append({
                                                        'file_path': str(jsonl_file.relative_to(version_dir)),
                                                        'line_number': line_num,
                                                        'array_index': array_idx if len(parsed_data) > 1 else None,
                                                        'record': item,
                                                        'record_id': f"{version}:{str(jsonl_file.relative_to(version_dir))}:{line_num}:{array_idx if len(parsed_data) > 1 else 'single'}"
                                                    })

                                    # 处理对象格式：{...}
                                    elif isinstance(parsed_data, dict):
                                        if self._match_record(parsed_data, input_query, intent_query,
                                                              value_query, target_numeric_value):
                                            version_results.append({
                                                'file_path': str(jsonl_file.relative_to(version_dir)),
                                                'line_number': line_num,
                                                'record': parsed_data,
                                                'record_id': f"{version}:{str(jsonl_file.relative_to(version_dir))}:{line_num}:single"
                                            })

                                except json.JSONDecodeError:
                                    pass
                except Exception as e:
                    print(f"搜索文件 {jsonl_file} 时出错: {e}")

            if version_results:
                results_by_version.append({
                    'version': version,
                    'results': version_results,
                    'count': len(version_results)
                })

        return {
            'total_versions_searched': len(target_versions),
            'total_matches': sum(vr['count'] for vr in results_by_version),
            'results_by_version': results_by_version
        }

    def _match_record(self, record: Dict, input_query: str, intent_query: str,
                      value_query: str, target_numeric_value: Optional[float]) -> bool:
        """
        检查记录是否匹配搜索条件
        """
        # 检查input字段
        if input_query.strip():
            record_input = record.get('input', '')
            if input_query.lower() not in record_input.lower():
                return False

        # 检查intent和value字段
        if intent_query.strip() or value_query.strip():
            outputs = record.get('output', [])
            if not outputs:
                return False

            intent_match = not intent_query.strip()  # 如果没有intent查询，则默认匹配
            value_match = not value_query.strip()  # 如果没有value查询，则默认匹配

            for output in outputs:
                if isinstance(output, dict):
                    # 检查intent
                    if intent_query.strip():
                        output_intent = output.get('intent', '')
                        if intent_query.lower() in output_intent.lower():
                            intent_match = True

                    # 检查value
                    if value_query.strip():
                        output_value = output.get('value', '')

                        # 如果是数值查询
                        if target_numeric_value is not None:
                            record_numeric_value = self.extract_numeric_value(str(output_value))
                            if record_numeric_value is not None and record_numeric_value == target_numeric_value:
                                value_match = True
                        else:
                            # 文本匹配
                            if value_query.lower() in str(output_value).lower():
                                value_match = True

                # 如果一个output匹配了所有条件，则记录匹配
                if intent_match and value_match:
                    return True

            return False

        return True

    # 保留原有的搜索方法以保持兼容性
    def search_by_input(self, query: str, all_versions: bool = True) -> List[Dict]:
        """
        按input字段搜索所有版本

        Args:
            query: 搜索关键词
            all_versions: 是否搜索所有版本

        Returns:
            搜索结果列表
        """
        results = []
        versions = self.get_all_versions() if all_versions else [self.get_all_versions()[0]]

        for version in versions:
            version_dir = self.base_dir / version

            # 递归搜索所有jsonl文件
            for jsonl_file in version_dir.rglob("*.jsonl"):
                try:
                    with open(jsonl_file, 'r', encoding='utf-8') as f:
                        for line_num, line in enumerate(f, 1):
                            line = line.strip()
                            if line:
                                try:
                                    parsed_data = json.loads(line)

                                    # 处理数组格式：[{...}] 或 [{...}, {...}]
                                    if isinstance(parsed_data, list):
                                        for item in parsed_data:
                                            if isinstance(item, dict) and query in item.get('input', ''):
                                                results.append({
                                                    'version': version,
                                                    'file_path': str(jsonl_file.relative_to(version_dir)),
                                                    'line_number': line_num,
                                                    'record': item,
                                                    'match_type': 'input'
                                                })

                                    # 处理对象格式：{...}
                                    elif isinstance(parsed_data, dict):
                                        if query in parsed_data.get('input', ''):
                                            results.append({
                                                'version': version,
                                                'file_path': str(jsonl_file.relative_to(version_dir)),
                                                'line_number': line_num,
                                                'record': parsed_data,
                                                'match_type': 'input'
                                            })
                                except json.JSONDecodeError:
                                    pass
                except Exception as e:
                    print(f"搜索文件 {jsonl_file} 时出错: {e}")

        return results

    def search_by_intent(self, query: str, latest_only: bool = True) -> List[Dict]:
        """
        按intent字段搜索

        Args:
            query: 搜索关键词
            latest_only: 是否只搜索最新版本

        Returns:
            搜索结果列表
        """
        results = []
        versions = [self.get_all_versions()[0]] if (
                latest_only and self.get_all_versions()) else self.get_all_versions()

        for version in versions:
            version_dir = self.base_dir / version

            # 递归搜索所有jsonl文件
            for jsonl_file in version_dir.rglob("*.jsonl"):
                try:
                    with open(jsonl_file, 'r', encoding='utf-8') as f:
                        for line_num, line in enumerate(f, 1):
                            line = line.strip()
                            if line:
                                try:
                                    parsed_data = json.loads(line)

                                    # 处理数组格式：[{...}] 或 [{...}, {...}]
                                    if isinstance(parsed_data, list):
                                        for item in parsed_data:
                                            if isinstance(item, dict):
                                                outputs = item.get('output', [])
                                                for output in outputs:
                                                    if isinstance(output, dict) and query in output.get('intent', ''):
                                                        results.append({
                                                            'version': version,
                                                            'file_path': str(jsonl_file.relative_to(version_dir)),
                                                            'line_number': line_num,
                                                            'record': item,
                                                            'match_type': 'intent'
                                                        })
                                                        break

                                    # 处理对象格式：{...}
                                    elif isinstance(parsed_data, dict):
                                        outputs = parsed_data.get('output', [])
                                        for output in outputs:
                                            if isinstance(output, dict) and query in output.get('intent', ''):
                                                results.append({
                                                    'version': version,
                                                    'file_path': str(jsonl_file.relative_to(version_dir)),
                                                    'line_number': line_num,
                                                    'record': parsed_data,
                                                    'match_type': 'intent'
                                                })
                                                break
                                except json.JSONDecodeError:
                                    pass
                except Exception as e:
                    print(f"搜索文件 {jsonl_file} 时出错: {e}")

        return results

    def get_record_history(self, input_text: str) -> List[Dict]:
        """获取特定input的所有版本历史"""
        history = []

        for version in self.get_all_versions():
            version_dir = self.base_dir / version

            for jsonl_file in version_dir.rglob("*.jsonl"):
                try:
                    with open(jsonl_file, 'r', encoding='utf-8') as f:
                        for line_num, line in enumerate(f, 1):
                            line = line.strip()
                            if line:
                                try:
                                    parsed_data = json.loads(line)

                                    # 处理数组格式：[{...}] 或 [{...}, {...}]
                                    if isinstance(parsed_data, list):
                                        for item in parsed_data:
                                            if isinstance(item, dict) and item.get('input') == input_text:
                                                history.append({
                                                    'version': version,
                                                    'file_path': str(jsonl_file.relative_to(version_dir)),
                                                    'line_number': line_num,
                                                    'record': item
                                                })

                                    # 处理对象格式：{...}
                                    elif isinstance(parsed_data, dict):
                                        if parsed_data.get('input') == input_text:
                                            history.append({
                                                'version': version,
                                                'file_path': str(jsonl_file.relative_to(version_dir)),
                                                'line_number': line_num,
                                                'record': parsed_data
                                            })
                                except json.JSONDecodeError:
                                    pass
                except Exception:
                    pass

        return history


# HTML模板 - 修复版
HTML_TEMPLATE = '''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>数据集版本管理系统 - 修复版</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { 
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: #f5f7fa;
            color: #333;
        }
        .header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px 0;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        .header-content {
            max-width: 1400px;
            margin: 0 auto;
            padding: 0 20px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .header h1 { font-size: 24px; }
        .status-info {
            font-size: 14px;
            opacity: 0.9;
        }
        .buffer-status {
            background: rgba(255,255,255,0.1);
            padding: 8px 12px;
            border-radius: 4px;
            margin-top: 8px;
            font-size: 12px;
            display: flex;
            align-items: center;
            gap: 10px;
        }
        .buffer-status.active {
            background: #e67e22;
            color: white;
        }
        .buffer-save-btn {
            padding: 4px 8px;
            background: #27ae60;
            color: white;
            border: none;
            border-radius: 3px;
            cursor: pointer;
            font-size: 11px;
            transition: all 0.2s;
        }
        .buffer-save-btn:hover {
            background: #229954;
        }
        .buffer-save-btn:disabled {
            background: #bdc3c7;
            cursor: not-allowed;
        }
        .edit-session-status {
            background: rgba(255,255,255,0.1);
            padding: 8px 12px;
            border-radius: 4px;
            margin-top: 8px;
            font-size: 12px;
        }
        .edit-session-status.active {
            background: #27ae60;
            color: white;
        }
        .header-actions {
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 10px;
        }
        .container {
            max-width: 1400px;
            margin: 0 auto;
            padding: 20px;
        }
        .tabs {
            background: white;
            border-radius: 8px;
            margin-bottom: 20px;
            overflow: hidden;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .tab-buttons {
            display: flex;
            border-bottom: 1px solid #e0e0e0;
        }
        .tab-button {
            padding: 15px 30px;
            background: none;
            border: none;
            cursor: pointer;
            font-size: 14px;
            color: #666;
            transition: all 0.3s;
            position: relative;
        }
        .tab-button:hover {
            background: #f5f5f5;
        }
        .tab-button.active {
            color: #667eea;
            font-weight: 500;
        }
        .tab-button.active::after {
            content: '';
            position: absolute;
            bottom: -1px;
            left: 0;
            right: 0;
            height: 2px;
            background: #667eea;
        }
        .tab-content {
            display: none;
            padding: 20px;
        }
        .tab-content.active {
            display: block;
        }
        .search-section {
            background: white;
            padding: 20px;
            border-radius: 8px;
            margin-bottom: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .advanced-search {
            display: grid;
            grid-template-columns: 1fr 1fr 1fr;
            gap: 20px;
            margin-bottom: 20px;
        }
        .search-field {
            display: flex;
            flex-direction: column;
            gap: 5px;
        }
        .search-field label {
            font-size: 14px;
            font-weight: 500;
            color: #333;
        }
        .search-field input {
            padding: 10px;
            border: 1px solid #ddd;
            border-radius: 4px;
            font-size: 14px;
        }
        .search-field input:focus {
            outline: none;
            border-color: #667eea;
            box-shadow: 0 0 0 2px rgba(102, 126, 234, 0.1);
        }
        .version-selection {
            background: #f8f9fa;
            padding: 15px;
            border-radius: 6px;
            margin-bottom: 20px;
        }
        .version-options {
            display: flex;
            gap: 15px;
            margin-bottom: 10px;
        }
        .version-option {
            display: flex;
            align-items: center;
            gap: 5px;
        }
        .version-option input[type="radio"] {
            margin: 0;
        }
        .version-option label {
            font-size: 14px;
            cursor: pointer;
        }
        .version-details {
            margin-top: 10px;
            display: none;
        }
        .version-details.active {
            display: block;
        }
        .version-checkboxes {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
            gap: 8px;
            margin-top: 10px;
        }
        .version-checkbox {
            display: flex;
            align-items: center;
            gap: 5px;
            font-size: 13px;
        }
        .search-actions {
            display: flex;
            gap: 10px;
            align-items: center;
        }
        .search-button {
            padding: 12px 24px;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-size: 14px;
            font-weight: 500;
        }
        .search-button:hover {
            background: #5a67d8;
        }
        .search-button:disabled {
            background: #ccc;
            cursor: not-allowed;
        }
        .clear-button {
            padding: 12px 20px;
            background: #718096;
            color: white;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-size: 14px;
        }
        .clear-button:hover {
            background: #4a5568;
        }
        .browser-section {
            display: grid;
            grid-template-columns: 300px 1fr;
            gap: 20px;
            height: 600px;
        }
        .tree-panel {
            background: white;
            border-radius: 8px;
            padding: 15px;
            overflow-y: auto;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .content-panel {
            background: white;
            border-radius: 8px;
            padding: 20px;
            overflow-y: auto;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .tree-item {
            padding: 5px 10px;
            cursor: pointer;
            user-select: none;
            border-radius: 4px;
            margin: 2px 0;
        }
        .tree-item:hover {
            background: #f5f5f5;
        }
        .tree-item.selected {
            background: #e8eaf6;
            color: #667eea;
        }
        .tree-folder {
            font-weight: 500;
        }
        .tree-file {
            padding-left: 20px;
            font-size: 14px;
        }
        .record-item {
            background: #f8f9fa;
            border: 1px solid #e0e0e0;
            border-radius: 4px;
            padding: 12px;
            margin-bottom: 10px;
        }
        .record-header {
            display: flex;
            justify-content: space-between;
            margin-bottom: 8px;
            font-size: 12px;
            color: #666;
        }
        .record-content {
            font-family: 'Courier New', monospace;
            font-size: 13px;
        }
        .record-input {
            color: #2c3e50;
            margin-bottom: 5px;
            word-wrap: break-word;
        }
        .record-output {
            color: #27ae60;
        }
        .search-result {
            background: white;
            border: 1px solid #e0e0e0;
            border-radius: 4px;
            padding: 15px;
            margin-bottom: 10px;
            position: relative;
        }
        .search-result-header {
            display: flex;
            justify-content: space-between;
            margin-bottom: 10px;
            font-size: 13px;
        }
        .version-badge {
            background: #667eea;
            color: white;
            padding: 2px 8px;
            border-radius: 3px;
            font-size: 12px;
        }
        .version-group {
            background: #f8f9fa;
            border-radius: 8px;
            padding: 0;
            margin-bottom: 15px;
            border: 1px solid #e0e0e0;
        }
        .version-group-header {
            background: #667eea;
            color: white;
            padding: 12px 15px;
            border-radius: 7px;
            font-weight: 500;
            cursor: pointer;
            display: flex;
            justify-content: space-between;
            align-items: center;
            transition: background-color 0.2s;
            user-select: none;
        }
        .version-group-header:hover {
            background: #5a67d8;
        }
        .version-stats {
            font-size: 13px;
            opacity: 0.9;
        }
        .view-details-btn {
            padding: 4px 12px;
            background: rgba(255,255,255,0.2);
            border: 1px solid rgba(255,255,255,0.3);
            color: white;
            border-radius: 4px;
            cursor: pointer;
            font-size: 12px;
            transition: all 0.2s;
        }
        .view-details-btn:hover {
            background: rgba(255,255,255,0.3);
            border-color: rgba(255,255,255,0.5);
        }

        /* 记录操作按钮 */
        .record-actions {
            position: absolute;
            top: 15px;
            right: 15px;
            display: flex;
            gap: 5px;
        }
        .record-action-btn {
            padding: 4px 8px;
            border: none;
            border-radius: 3px;
            cursor: pointer;
            font-size: 11px;
            transition: all 0.2s;
        }
        .edit-btn {
            background: #3498db;
            color: white;
        }
        .edit-btn:hover {
            background: #2980b9;
        }
        .delete-btn {
            background: #e74c3c;
            color: white;
        }
        .delete-btn:hover {
            background: #c0392b;
        }
        .record-action-btn:disabled {
            background: #bdc3c7;
            cursor: not-allowed;
        }

        /* 模态框样式 */
        .modal-overlay {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            display: none;
            justify-content: center;
            align-items: center;
            z-index: 1000;
        }
        .modal-overlay.active {
            display: flex;
        }
        .modal-content {
            background: white;
            border-radius: 8px;
            width: 90%;
            max-width: 800px;
            max-height: 80%;
            overflow: hidden;
            box-shadow: 0 4px 20px rgba(0,0,0,0.3);
        }
        .modal-header {
            background: #667eea;
            color: white;
            padding: 15px 20px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .modal-header h3 {
            margin: 0;
            font-size: 18px;
        }
        .modal-header-buttons {
            display: flex;
            align-items: center;
            gap: 10px;
        }
        .buffer-btn {
            padding: 6px 12px;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-size: 12px;
            transition: all 0.2s;
        }
        .buffer-btn.success {
            background: #27ae60;
            color: white;
        }
        .buffer-btn.success:hover {
            background: #229954;
        }
        .buffer-btn.danger {
            background: #e74c3c;
            color: white;
        }
        .buffer-btn.danger:hover {
            background: #c0392b;
        }
        .buffer-btn:disabled {
            background: #bdc3c7;
            cursor: not-allowed;
        }
        .modal-close {
            background: none;
            border: none;
            color: white;
            font-size: 24px;
            cursor: pointer;
            padding: 0;
            width: 30px;
            height: 30px;
            display: flex;
            align-items: center;
            justify-content: center;
            border-radius: 4px;
        }
        .modal-close:hover {
            background: rgba(255,255,255,0.2);
        }
        .modal-body {
            padding: 20px;
            max-height: 60vh;
            overflow-y: auto;
        }
        .modal-stats {
            background: #e8f4fd;
            border: 1px solid #b3d9f7;
            border-radius: 4px;
            padding: 10px;
            margin-bottom: 15px;
            font-size: 14px;
        }

        /* 可视化编辑器样式 */
        .edit-form {
            display: flex;
            flex-direction: column;
            gap: 15px;
        }
        .form-group {
            display: flex;
            flex-direction: column;
            gap: 5px;
        }
        .form-group label {
            font-weight: 500;
            color: #333;
        }
        .form-group input,
        .form-group textarea {
            padding: 8px;
            border: 1px solid #ddd;
            border-radius: 4px;
            font-size: 14px;
        }
        .form-group input:focus,
        .form-group textarea:focus {
            outline: none;
            border-color: #667eea;
            box-shadow: 0 0 0 2px rgba(102, 126, 234, 0.1);
        }
        .output-section {
            border: 1px solid #e0e0e0;
            border-radius: 4px;
            padding: 15px;
            background: #f8f9fa;
        }
        .output-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 10px;
        }
        .output-item {
            background: white;
            border: 1px solid #ddd;
            border-radius: 4px;
            padding: 10px;
            margin-bottom: 10px;
            position: relative;
        }
        .output-item-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 8px;
            font-size: 12px;
            color: #666;
        }
        .output-fields {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 10px;
        }
        .remove-output-btn {
            position: absolute;
            top: 5px;
            right: 5px;
            background: #e74c3c;
            color: white;
            border: none;
            border-radius: 3px;
            width: 20px;
            height: 20px;
            cursor: pointer;
            font-size: 12px;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .remove-output-btn:hover {
            background: #c0392b;
        }
        .add-output-btn {
            background: #27ae60;
            color: white;
            border: none;
            border-radius: 4px;
            padding: 6px 12px;
            cursor: pointer;
            font-size: 12px;
        }
        .add-output-btn:hover {
            background: #229954;
        }

        .action-buttons {
            margin-top: 15px;
            display: flex;
            gap: 10px;
        }
        .action-button {
            padding: 8px 16px;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-size: 14px;
        }
        .action-button:hover {
            background: #5a67d8;
        }
        .action-button.secondary {
            background: #718096;
        }
        .action-button.secondary:hover {
            background: #4a5568;
        }
        .edit-panel {
            background: white;
            border-radius: 8px;
            padding: 20px;
            margin-top: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .edit-textarea {
            width: 100%;
            min-height: 300px;
            padding: 10px;
            border: 1px solid #ddd;
            border-radius: 4px;
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 13px;
            line-height: 1.4;
        }
        .line-number-hint {
            background: #f0f0f0;
            padding: 8px;
            margin-bottom: 10px;
            border-radius: 4px;
            font-size: 12px;
            color: #666;
        }
        .edit-status {
            margin-top: 5px;
            font-size: 12px;
            color: #666;
        }
        select {
            padding: 8px;
            border: 1px solid #ddd;
            border-radius: 4px;
            font-size: 14px;
            margin-bottom: 10px;
        }
        .loading {
            text-align: center;
            padding: 20px;
            color: #666;
        }
        .empty-state {
            text-align: center;
            padding: 40px;
            color: #999;
        }
        .empty-input {
            color: #999;
            font-style: italic;
        }
        .search-controls {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 15px;
        }
        .search-stats {
            background: #e8f4fd;
            border: 1px solid #b3d9f7;
            border-radius: 4px;
            padding: 10px;
            font-size: 14px;
        }
        .expand-controls {
            display: flex;
            gap: 10px;
        }
        .expand-btn {
            padding: 6px 12px;
            background: #718096;
            color: white;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-size: 12px;
        }
        .expand-btn:hover {
            background: #4a5568;
        }
        .value-hint {
            font-size: 12px;
            color: #666;
            margin-top: 2px;
            font-style: italic;
        }
        .record-modified {
            border-left: 4px solid #e67e22;
            background: #fef9e7;
        }
        .debug-info {
            background: #fff3cd;
            border: 1px solid #ffeaa7;
            padding: 10px;
            border-radius: 4px;
            margin: 10px 0;
            font-size: 12px;
            font-family: monospace;
        }
    </style>
</head>
<body>
    <div class="header">
        <div class="header-content">
            <div>
                <h1>数据集版本管理系统 - 修复版</h1>
                <div class="status-info" id="statusInfo">
                    加载中...
                </div>
                <div class="buffer-status" id="bufferStatus" style="display: none;">
                    缓冲版本未激活
                    <button class="buffer-save-btn" onclick="saveBufferVersionFromHeader()" id="headerSaveBtn" style="display: none;">
                        保存修改
                    </button>
                </div>
                <div class="edit-session-status" id="editSessionStatus" style="display: none;">
                    编辑会话未激活
                </div>
            </div>
            <div class="header-actions">
                <button class="action-button" onclick="createNewVersion()">
                    创建新版本
                </button>
            </div>
        </div>
    </div>

    <div class="container">


        <!-- 高级搜索区域 -->
        <div class="search-section">
            <h3 style="margin-bottom: 15px;">高级组合搜索</h3>

            <!-- 搜索字段 -->
            <div class="advanced-search">
                <div class="search-field">
                    <label for="inputQuery">Input 关键词：</label>
                    <input type="text" id="inputQuery" placeholder="例如: 开始">
                </div>
                <div class="search-field">
                    <label for="intentQuery">Intent 关键词：</label>
                    <input type="text" id="intentQuery" placeholder="例如: 设置色温">
                </div>
                <div class="search-field">
                    <label for="valueQuery">Value 匹配：</label>
                    <input type="text" id="valueQuery" placeholder="例如: 45 或 4° 或 -10">
                    <div class="value-hint">支持数值匹配：45, 4°, 4%, -10, +10 等</div>
                </div>
            </div>

            <!-- 版本选择 -->
            <div class="version-selection">
                <h4 style="margin-bottom: 10px;">搜索版本范围：</h4>
                <div class="version-options">
                    <div class="version-option">
                        <input type="radio" id="latest3" name="versionSelection" value="latest_3" checked>
                        <label for="latest3">最新 3 个版本</label>
                    </div>
                    <div class="version-option">
                        <input type="radio" id="latest5" name="versionSelection" value="latest_5">
                        <label for="latest5">最新 5 个版本</label>
                    </div>
                    <div class="version-option">
                        <input type="radio" id="latest10" name="versionSelection" value="latest_10">
                        <label for="latest10">最新 10 个版本</label>
                    </div>
                    <div class="version-option">
                        <input type="radio" id="allVersions" name="versionSelection" value="all">
                        <label for="allVersions">所有版本</label>
                    </div>
                    <div class="version-option">
                        <input type="radio" id="selectedVersions" name="versionSelection" value="selected">
                        <label for="selectedVersions">指定版本</label>
                    </div>
                </div>

                <div id="versionCheckboxes" class="version-details">
                    <div class="version-checkboxes" id="versionCheckboxList">
                        <!-- 版本复选框将在这里动态生成 -->
                    </div>
                </div>
            </div>

            <!-- 搜索操作 -->
            <div class="search-actions">
                <button class="search-button" onclick="performAdvancedSearch()">
                    执行搜索
                </button>
                <button class="clear-button" onclick="clearSearchFields()">
                    清空条件
                </button>
                <span id="searchProgress" style="margin-left: 10px; color: #666; display: none;">
                    搜索中...
                </span>
            </div>

            <!-- 搜索结果 -->
            <div id="advancedSearchResults"></div>
        </div>

        <!-- 搜索结果详情模态框 -->
        <div class="modal-overlay" id="resultModal">
            <div class="modal-content">
                <div class="modal-header">
                    <h3 id="modalTitle">版本详情</h3>
                    <div class="modal-header-buttons">
                        <button class="buffer-btn success" onclick="saveBufferVersion()" id="modalSaveBtn" style="display: none;">
                            保存修改
                        </button>
                        <button class="buffer-btn danger" onclick="discardBufferVersion()" id="modalDiscardBtn" style="display: none;">
                            放弃修改
                        </button>
                        <button class="modal-close" onclick="closeResultModal()">&times;</button>
                    </div>
                </div>
                <div class="modal-body" id="modalBody">
                    <!-- 详细结果将在这里显示 -->
                </div>
            </div>
        </div>

        <!-- 记录编辑模态框 -->
        <div class="modal-overlay" id="editModal">
            <div class="modal-content">
                <div class="modal-header">
                    <h3 id="editModalTitle">编辑记录</h3>
                    <button class="modal-close" onclick="closeEditModal()">&times;</button>
                </div>
                <div class="modal-body" id="editModalBody">
                    <form class="edit-form" id="recordEditForm">
                        <div class="form-group">
                            <label for="editInput">Input:</label>
                            <textarea id="editInput" rows="3" placeholder="输入内容"></textarea>
                        </div>

                        <div class="output-section">
                            <div class="output-header">
                                <label>Output:</label>
                                <button type="button" class="add-output-btn" onclick="addOutputItem()">添加输出项</button>
                            </div>
                            <div id="outputContainer">
                                <!-- 动态生成的输出项 -->
                            </div>
                        </div>

                        <div class="action-buttons">
                            <button type="button" class="action-button" onclick="saveRecord()">保存</button>
                            <button type="button" class="action-button secondary" onclick="closeEditModal()">取消</button>
                        </div>
                    </form>
                </div>
            </div>
        </div>

        <!-- 标签页 -->
        <div class="tabs">
            <div class="tab-buttons">
                <button class="tab-button active" onclick="switchTab('browse')">版本浏览</button>
                <button class="tab-button" onclick="switchTab('edit')">数据编辑</button>
                <button class="tab-button" onclick="switchTab('history')">版本历史</button>
            </div>

            <!-- 版本浏览标签 -->
            <div id="browseTab" class="tab-content active">
                <div style="margin-bottom: 15px;">
                    <label>选择版本: </label>
                    <select id="versionSelect" onchange="loadVersion()">
                        <option value="">加载中...</option>
                    </select>
                </div>
                <div class="browser-section">
                    <div class="tree-panel" id="treePanel">
                        <div class="empty-state">请选择版本</div>
                    </div>
                    <div class="content-panel" id="contentPanel">
                        <div class="empty-state">请选择文件查看内容</div>
                    </div>
                </div>
            </div>

            <!-- 数据编辑标签 -->
            <div id="editTab" class="tab-content">
                <div style="margin-bottom: 15px;">
                    <p>当前编辑文件: <strong id="editingFile">未选择</strong></p>
                </div>

                <!-- 编辑会话控制区域 -->
                <div style="background: #f8f9fa; padding: 15px; border-radius: 8px; margin-bottom: 15px;">
                    <h4 style="margin-bottom: 10px;">编辑会话管理</h4>
                    <div style="display: flex; gap: 10px; margin-bottom: 10px;">
                        <button class="action-button" onclick="startEditSession()" id="startEditBtn">
                            开始编辑会话
                        </button>
                        <button class="action-button secondary" onclick="endEditSession()" id="endEditBtn" disabled>
                            结束编辑会话
                        </button>
                    </div>
                    <div id="editSessionInfo" style="font-size: 14px; color: #666;">
                        编辑会话未启动。开始编辑会话将立即创建新版本，所有编辑操作都在该版本中进行。
                    </div>
                </div>

                <div>
                    <label>操作类型: </label>
                    <select id="operationType">
                        <option value="append">追加</option>
                        <option value="replace">替换</option>
                        <option value="modify">修改</option>
                    </select>
                </div>

                <div class="edit-panel">
                    <div class="line-number-hint">
                        <strong>编辑说明：</strong><br>
                        • 格式：行号: JSON数据<br>
                        • 行号仅供参考，保存时会被忽略<br>
                        • 修改操作时，请保持行号对应关系<br>
                        • 编辑会话模式下，更改直接保存到当前编辑版本
                    </div>
                    <textarea id="editContent" class="edit-textarea" placeholder="输入JSONL数据，每行一个JSON对象"></textarea>
                    <div class="edit-status" id="editStatus"></div>
                    <div class="action-buttons">
                        <button class="action-button" onclick="saveChanges()" id="saveBtn" disabled>
                            <span id="saveButtonText">请先开始编辑会话</span>
                        </button>
                        <button class="action-button secondary" onclick="clearEdit()">清空</button>
                    </div>
                </div>

                <div style="margin-top: 20px;">
                    <h4>上传替换文件</h4>
                    <input type="file" id="fileUpload" accept=".jsonl">
                    <button class="action-button" onclick="uploadFile()" id="uploadBtn" disabled>上传替换</button>
                </div>
            </div>

            <!-- 版本历史标签 -->
            <div id="historyTab" class="tab-content">
                <div style="margin-bottom: 20px;">
                    <label>输入要查询的Input文本: </label>
                    <div class="search-box" style="max-width: 500px;">
                        <input type="text" id="historySearch" placeholder="输入完整的input文本">
                        <button onclick="searchHistory()">查询历史</button>
                    </div>
                </div>
                <div id="historyResults"></div>
            </div>
        </div>
    </div>

    <script>
        let currentVersion = '';
        let currentFile = '';
        let baseDir = '';
        let editSessionActive = false;
        let currentEditVersion = null;
        let allVersions = [];

        // 缓冲版本相关变量
        let bufferActive = false;
        let bufferVersion = null;
        let bufferBaseVersion = null;
        let bufferChanges = {};

        // 当前编辑的记录信息
        let currentEditRecord = null;

        // HTML转义函数
        function escapeHtml(text) {
            if (typeof text !== 'string') return text;
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        // 调试日志函数
        function debugLog(message, data = null) {
            console.log(`[DEBUG] ${message}`, data || '');
        }

        // 初始化
        window.onload = function() {
            loadStatus();
            loadVersions();
            enhanceEditArea();
            setupVersionSelection();
            updateBufferStatus(); // 确保初始化时就检查缓冲版本状态
        };

        // ==================== 缓冲版本管理功能 ====================

        // 头部保存按钮功能（与模态框保存按钮相同）
        function saveBufferVersionFromHeader() {
            debugLog('头部保存按钮被点击');
            saveBufferVersion();
        }

        // 自动创建缓冲版本（如果不存在）
        function ensureBufferVersion() {
            return new Promise((resolve, reject) => {
                debugLog('ensureBufferVersion 被调用', {
                    bufferActive: bufferActive,
                    currentVersion: currentVersion
                });

                if (bufferActive) {
                    debugLog('缓冲版本已存在，直接resolve');
                    resolve();
                    return;
                }

                if (!currentVersion) {
                    reject('请先选择一个版本作为基础版本');
                    return;
                }

                debugLog('开始创建缓冲版本', { base_version: currentVersion });

                fetch('/api/buffer/create', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({base_version: currentVersion})
                })
                .then(response => response.json())
                .then(data => {
                    debugLog('缓冲版本创建响应', data);
                    if (data.success) {
                        bufferActive = true;
                        bufferVersion = data.buffer_version;
                        bufferBaseVersion = data.base_version;
                        // 不重置 bufferChanges，保持现有状态
                        updateModalButtons();
                        updateBufferStatus(); // 立即同步状态
                        debugLog('缓冲版本创建成功', {
                            bufferVersion: bufferVersion,
                            bufferActive: bufferActive
                        });
                        resolve();
                    } else {
                        reject('创建缓冲版本失败: ' + data.error);
                    }
                })
                .catch(error => {
                    debugLog('创建缓冲版本错误', error);
                    reject('创建缓冲版本时发生错误: ' + error);
                });
            });
        }

        // 更新模态框按钮状态
        function updateModalButtons() {
            const saveBtn = document.getElementById('modalSaveBtn');
            const discardBtn = document.getElementById('modalDiscardBtn');

            if (!saveBtn || !discardBtn) return;

            debugLog('更新模态框按钮状态', {
                bufferActive: bufferActive,
                changeCount: Object.keys(bufferChanges).length
            });

            if (bufferActive && Object.keys(bufferChanges).length > 0) {
                saveBtn.style.display = 'inline-block';
                discardBtn.style.display = 'inline-block';
                saveBtn.textContent = `保存修改 (${Object.keys(bufferChanges).length})`;
                discardBtn.textContent = '放弃修改';
            } else if (bufferActive) {
                saveBtn.style.display = 'none';
                discardBtn.style.display = 'inline-block';
                discardBtn.textContent = '放弃修改';
            } else {
                saveBtn.style.display = 'none';
                discardBtn.style.display = 'none';
            }
        }

        // 更新缓冲版本状态显示
        function updateBufferStatus() {
            debugLog('更新缓冲版本状态 - 开始请求');

            fetch('/api/buffer/status')
                .then(response => response.json())
                .then(data => {
                    debugLog('缓冲版本状态响应', data);

                    bufferActive = data.active;
                    bufferVersion = data.buffer_version;
                    bufferBaseVersion = data.base_version;
                    bufferChanges = data.changes || {};

                    const bufferStatusDiv = document.getElementById('bufferStatus');
                    const headerSaveBtn = document.getElementById('headerSaveBtn');

                    if (bufferActive) {
                        bufferStatusDiv.style.display = 'block';
                        bufferStatusDiv.className = 'buffer-status active';
                        const statusText = `缓冲版本活跃: ${bufferVersion} (${data.change_count} 项修改)`;

                        // 更新状态文本，保留保存按钮
                        const textNode = bufferStatusDiv.firstChild;
                        if (textNode && textNode.nodeType === Node.TEXT_NODE) {
                            textNode.textContent = statusText;
                        } else {
                            // 如果没有文本节点，创建一个
                            bufferStatusDiv.insertBefore(document.createTextNode(statusText), bufferStatusDiv.firstElementChild);
                        }

                        // 显示头部保存按钮（如果有修改）
                        if (data.change_count > 0) {
                            headerSaveBtn.style.display = 'inline-block';
                            headerSaveBtn.textContent = `保存修改 (${data.change_count})`;
                        } else {
                            headerSaveBtn.style.display = 'none';
                        }
                    } else {
                        bufferStatusDiv.style.display = 'none';
                        headerSaveBtn.style.display = 'none';
                    }

                    updateModalButtons();
                    debugLog('缓冲版本状态更新完成', {
                        bufferActive: bufferActive,
                        changeCount: data.change_count
                    });
                })
                .catch(error => {
                    debugLog('获取缓冲版本状态失败', error);
                    // 即使获取状态失败，也要更新按钮状态
                    updateModalButtons();
                });
        }

        // 保存缓冲版本
        function saveBufferVersion() {
            debugLog('saveBufferVersion 被调用', {
                bufferActive: bufferActive,
                changeCount: Object.keys(bufferChanges).length
            });

            // 强制同步状态 - 关键修复
            fetch('/api/buffer/status')
                .then(response => {
                    debugLog('状态响应状态码', response.status);
                    if (!response.ok) {
                        throw new Error(`服务器错误: ${response.status} ${response.statusText}`);
                    }
                    return response.json().catch(err => {
                        throw new Error('响应不是有效的JSON格式');
                    });
                })
                .then(statusData => {
                    debugLog('状态检查完成', statusData);

                    // 使用后端返回的真实状态
                    bufferActive = statusData.active;

                    if (!statusData.active) {
                        alert('缓冲版本已丢失，请重新编辑记录以创建新的缓冲版本');
                        return;
                    }

                    const changeCount = statusData.change_count || 0;
                    if (changeCount === 0 && Object.keys(bufferChanges).length === 0) {
                        alert('没有任何修改，无需保存');
                        return;
                    }

                    if (confirm(`确定要保存所有修改并创建新版本吗？\n共有 ${changeCount} 项修改。`)) {
                        debugLog('用户确认保存，开始POST请求');

                        // 关键修复：确保发送正确的JSON
                        const savePayload = {};
                        if (bufferVersion) {
                            // 可选：使用有意义的版本名
                            savePayload.final_version_name = bufferVersion.replace('buffer_', '');
                        }

                        fetch('/api/buffer/save', {
                            method: 'POST',
                            headers: {
                                'Content-Type': 'application/json',
                                'Accept': 'application/json'
                            },
                            body: JSON.stringify(savePayload)
                        })
                        .then(response => {
                            debugLog('保存响应状态', response.status);

                            // 关键：检查响应类型
                            const contentType = response.headers.get('content-type');
                            if (!contentType || !contentType.includes('application/json')) {
                                return response.text().then(text => {
                                    throw new Error(`服务器返回了HTML而不是JSON: ${text.substring(0, 100)}`);
                                });
                            }

                            if (!response.ok) {
                                return response.json().then(err => {
                                    throw new Error(err.error || `HTTP ${response.status}`);
                                });
                            }
                            return response.json();
                        })
                        .then(data => {
                            debugLog('保存成功响应', data);

                            if (data.success) {
                                alert(`🎉 保存成功！新版本: ${data.new_version}`);

                                // 重置缓冲状态
                                bufferActive = false;
                                bufferVersion = null;
                                bufferBaseVersion = null;
                                bufferChanges = {};

                                // 强制刷新所有状态
                                updateBufferStatus();
                                loadVersions();
                                closeResultModal();

                                // 延迟刷新搜索结果
                                setTimeout(() => {
                                    refreshSearchToNewVersion();
                                }, 1000);

                            } else {
                                // 处理业务逻辑错误
                                if (data.error && data.error.includes('没有活跃的缓冲版本')) {
                                    alert('缓冲版本已过期，请重新编辑记录');
                                    forceSyncBufferStatus();
                                } else {
                                    alert('保存失败: ' + (data.error || '未知原因'));
                                }
                            }
                        })
                        .catch(error => {
                            debugLog('保存错误详情', {
                                message: error.message,
                                stack: error.stack
                            });

                            // 提供具体的错误信息
                            if (error.message.includes('415')) {
                                alert('❌ 服务器不接受请求格式，请联系管理员');
                            } else if (error.message.includes('JSON')) {
                                alert('❌ 服务器响应格式错误: ' + error.message);
                            } else if (error.message.includes('网络') || error.message.includes('fetch')) {
                                alert('❌ 网络连接失败，请检查网络并重试');
                            } else {
                                alert('❌ 保存失败: ' + error.message);
                            }
                        });
                    }
                })
                .catch(error => {
                    debugLog('状态检查失败', {
                        message: error.message,
                        stack: error.stack
                    });
                    alert('无法获取缓冲状态，请刷新页面后重试');
                });
        }

        // 刷新搜索到新版本
        function refreshSearchToNewVersion() {
            // 检查是否有搜索条件
            const inputQuery = document.getElementById('inputQuery').value.trim();
            const intentQuery = document.getElementById('intentQuery').value.trim();
            const valueQuery = document.getElementById('valueQuery').value.trim();

            if (inputQuery || intentQuery || valueQuery) {
                // 重新执行搜索，这次会搜索包含新版本的结果
                performAdvancedSearch();

                // 显示提示信息
                setTimeout(() => {
                    alert(`搜索已刷新到新版本 ${currentVersion}，所有修改已生效！`);
                }, 1000);
            }
        }

        // 放弃缓冲版本
        function discardBufferVersion() {
            if (!bufferActive) {
                alert('没有活跃的缓冲版本');
                return;
            }

            // 先获取最新状态
            fetch('/api/buffer/status')
                .then(response => response.json())
                .then(statusData => {
                    const changeCount = statusData.change_count || 0;
                    const message = changeCount > 0 ? 
                        `确定要放弃缓冲版本吗？\\n将丢失 ${changeCount} 项修改，此操作不可恢复。` :
                        `确定要放弃缓冲版本吗？`;

                    if (confirm(message)) {
                        fetch('/api/buffer/discard', {
                            method: 'POST'
                        })
                        .then(response => response.json())
                        .then(data => {
                            if (data.success) {
                                alert(`缓冲版本已放弃: ${data.discarded_buffer}`);

                                // 清理缓冲状态
                                bufferActive = false;
                                bufferVersion = null;
                                bufferBaseVersion = null;
                                bufferChanges = {};

                                updateBufferStatus();
                                closeResultModal(); // 关闭模态框

                                // 重新执行搜索以显示原始版本的结果（不带修改标记）
                                setTimeout(() => {
                                    refreshSearchResults();
                                }, 500);

                            } else {
                                alert('放弃缓冲版本失败: ' + data.error);
                            }
                        })
                        .catch(error => {
                            alert('放弃时发生错误: ' + error);
                        });
                    }
                })
                .catch(error => {
                    alert('获取状态失败，无法放弃');
                });
        }

        // ==================== 记录编辑功能 ====================

        // 通过ID编辑记录
        function editRecordById(resultId) {
            const recordData = currentSearchResults[resultId];
            if (!recordData) {
                alert('记录数据不存在');
                return;
            }
            editRecord(recordData);
        }

        // 通过ID删除记录
        function deleteRecordById(resultId) {
            const recordData = currentSearchResults[resultId];
            if (!recordData) {
                alert('记录数据不存在');
                return;
            }
            deleteRecord(recordData);
        }

        // 编辑记录
        function editRecord(recordData) {
            debugLog('编辑记录被调用', recordData);

            // 自动创建缓冲版本（如果不存在）
            ensureBufferVersion().then(() => {
                currentEditRecord = recordData;

                // 设置模态框标题
                document.getElementById('editModalTitle').textContent = `编辑记录 - 行 ${recordData.line_number}`;

                // 填充表单数据
                document.getElementById('editInput').value = recordData.record.input || '';

                // 清空输出容器
                const outputContainer = document.getElementById('outputContainer');
                outputContainer.innerHTML = '';

                // 添加现有的输出项
                const outputs = recordData.record.output || [];
                outputs.forEach((output, index) => {
                    addOutputItem(output.intent || '', output.value || '');
                });

                // 如果没有输出项，添加一个空的
                if (outputs.length === 0) {
                    addOutputItem();
                }

                // 显示模态框
                document.getElementById('editModal').classList.add('active');
            }).catch(error => {
                alert(error);
            });
        }

        // 删除记录
        function deleteRecord(recordData) {
            debugLog('删除记录被调用', recordData);

            // 自动创建缓冲版本（如果不存在）
            ensureBufferVersion().then(() => {
                const confirmMsg = `确定要删除这条记录吗？\\n文件: ${recordData.file_path}\\n行: ${recordData.line_number}`;
                if (confirm(confirmMsg)) {
                    debugLog('开始删除记录请求');

                    fetch('/api/buffer/record/delete', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({
                            file_path: recordData.file_path,
                            line_number: recordData.line_number,
                            array_index: recordData.array_index || null
                        })
                    })
                    .then(response => response.json())
                    .then(data => {
                        debugLog('删除记录响应', data);

                        if (data.success) {
                            // 更新本地缓冲变更记录
                            const recordKey = `${recordData.file_path}:${recordData.line_number}`;
                            const arrayKey = recordData.array_index !== null && recordData.array_index !== undefined ? 
                                `${recordKey}[${recordData.array_index}]` : recordKey;
                            bufferChanges[arrayKey] = { action: 'delete' };

                            // 从本地搜索结果中移除已删除的记录
                            removeLocalSearchResult(recordData);

                            alert('记录删除成功');
                            updateModalButtons();

                            // 立即同步后端状态
                            updateBufferStatus();

                            refreshCurrentModal();
                        } else {
                            alert('删除失败: ' + data.error);
                        }
                    })
                    .catch(error => {
                        debugLog('删除记录错误', error);
                        alert('删除时发生错误: ' + error);
                    });
                }
            }).catch(error => {
                alert(error);
            });
        }

        // 从本地搜索结果中移除记录
        function removeLocalSearchResult(deletedRecord) {
            if (!window.searchResultsData) return;

            // 从搜索结果数据中移除对应的记录
            window.searchResultsData.results_by_version.forEach(versionGroup => {
                versionGroup.results = versionGroup.results.filter(result => {
                    return !(result.file_path === deletedRecord.file_path && 
                             result.line_number === deletedRecord.line_number &&
                             result.array_index === deletedRecord.array_index);
                });
                versionGroup.count = versionGroup.results.length;
            });

            // 更新总匹配数
            window.searchResultsData.total_matches = window.searchResultsData.results_by_version
                .reduce((total, versionGroup) => total + versionGroup.count, 0);

            // 从当前搜索结果存储中移除
            Object.keys(currentSearchResults).forEach(key => {
                const result = currentSearchResults[key];
                if (result.file_path === deletedRecord.file_path && 
                    result.line_number === deletedRecord.line_number &&
                    result.array_index === deletedRecord.array_index) {
                    delete currentSearchResults[key];
                }
            });
        }

        // 添加输出项
        function addOutputItem(intent = '', value = '') {
            const outputContainer = document.getElementById('outputContainer');
            const outputIndex = outputContainer.children.length;

            const outputItem = document.createElement('div');
            outputItem.className = 'output-item';
            outputItem.innerHTML = `
                <div class="output-item-header">
                    <span>输出项 ${outputIndex + 1}</span>
                    <button type="button" class="remove-output-btn" onclick="removeOutputItem(this)">×</button>
                </div>
                <div class="output-fields">
                    <div class="form-group">
                        <label>Intent:</label>
                        <input type="text" name="intent" value="${escapeHtml(intent)}" placeholder="意图">
                    </div>
                    <div class="form-group">
                        <label>Value:</label>
                        <input type="text" name="value" value="${escapeHtml(value)}" placeholder="值">
                    </div>
                </div>
            `;

            outputContainer.appendChild(outputItem);
        }

        // 删除输出项
        function removeOutputItem(button) {
            const outputItem = button.closest('.output-item');
            outputItem.remove();

            // 重新编号
            const outputContainer = document.getElementById('outputContainer');
            Array.from(outputContainer.children).forEach((item, index) => {
                const header = item.querySelector('.output-item-header span');
                header.textContent = `输出项 ${index + 1}`;
            });
        }

        // 保存记录
        function saveRecord() {
            debugLog('保存记录被调用', currentEditRecord);

            if (!currentEditRecord || !bufferActive) {
                alert('保存失败：缓冲版本未激活或记录信息丢失');
                return;
            }

            // 收集表单数据
            const input = document.getElementById('editInput').value;
            const outputItems = [];

            const outputContainer = document.getElementById('outputContainer');
            Array.from(outputContainer.children).forEach(item => {
                const intent = item.querySelector('input[name="intent"]').value;
                const value = item.querySelector('input[name="value"]').value;
                if (intent.trim() || value.trim()) {
                    outputItems.push({
                        intent: intent.trim(),
                        value: value.trim()
                    });
                }
            });

            const newRecord = {
                input: input,
                output: outputItems
            };

            debugLog('准备保存的记录数据', newRecord);

            // 发送更新请求
            fetch('/api/buffer/record/update', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    file_path: currentEditRecord.file_path,
                    line_number: currentEditRecord.line_number,
                    array_index: currentEditRecord.array_index || null,
                    new_record: newRecord
                })
            })
            .then(response => response.json())
            .then(data => {
                debugLog('保存记录响应', data);

                if (data.success) {
                    // 更新本地缓冲变更记录
                    const recordKey = `${currentEditRecord.file_path}:${currentEditRecord.line_number}`;
                    const arrayKey = currentEditRecord.array_index !== null && currentEditRecord.array_index !== undefined ? 
                        `${recordKey}[${currentEditRecord.array_index}]` : recordKey;
                    bufferChanges[arrayKey] = { action: 'update', data: newRecord };

                    // 更新本地搜索结果数据以显示修改后的内容
                    updateLocalSearchResult(currentEditRecord, newRecord);

                    alert('记录保存成功');
                    closeEditModal();
                    updateModalButtons();

                    // 立即同步后端状态
                    updateBufferStatus();

                    refreshCurrentModal();
                } else {
                    alert('保存失败: ' + data.error);
                }
            })
            .catch(error => {
                debugLog('保存记录错误', error);
                alert('保存时发生错误: ' + error);
            });
        }

        // 更新本地搜索结果数据
        function updateLocalSearchResult(editRecord, newRecord) {
            if (!window.searchResultsData) return;

            // 更新搜索结果数据中对应的记录
            window.searchResultsData.results_by_version.forEach(versionGroup => {
                versionGroup.results.forEach(result => {
                    if (result.file_path === editRecord.file_path && 
                        result.line_number === editRecord.line_number &&
                        result.array_index === editRecord.array_index) {
                        result.record = newRecord;
                    }
                });
            });

            // 更新当前搜索结果存储
            Object.keys(currentSearchResults).forEach(key => {
                const result = currentSearchResults[key];
                if (result.file_path === editRecord.file_path && 
                    result.line_number === editRecord.line_number &&
                    result.array_index === editRecord.array_index) {
                    result.record = newRecord;
                }
            });
        }

        // 刷新当前模态框内容
        function refreshCurrentModal() {
            // 重新执行当前显示的搜索结果
            if (window.searchResultsData) {
                const modalTitle = document.getElementById('modalTitle').textContent;
                if (modalTitle.includes('所有搜索结果')) {
                    showAllResults();
                } else {
                    // 提取版本号并刷新
                    const versionMatch = modalTitle.match(/版本 (\d+)/);
                    if (versionMatch) {
                        showVersionDetails(versionMatch[1]);
                    }
                }
            }
        }

        // 关闭编辑模态框
        function closeEditModal() {
            document.getElementById('editModal').classList.remove('active');
            currentEditRecord = null;
        }

        // ==================== 搜索结果相关功能 ====================

        // 刷新搜索结果（重新执行搜索）
        function refreshSearchResults() {
            // 检查是否有搜索条件
            const inputQuery = document.getElementById('inputQuery').value.trim();
            const intentQuery = document.getElementById('intentQuery').value.trim();
            const valueQuery = document.getElementById('valueQuery').value.trim();

            if (inputQuery || intentQuery || valueQuery) {
                performAdvancedSearch();
            }
        }

        // 清空搜索结果
        function clearSearchResults() {
            document.getElementById('advancedSearchResults').innerHTML = '';
        }

        // ==================== 原有功能保持不变 ====================

        // 设置版本选择功能
        function setupVersionSelection() {
            const versionOptions = document.querySelectorAll('input[name="versionSelection"]');
            versionOptions.forEach(option => {
                option.addEventListener('change', function() {
                    const checkboxes = document.getElementById('versionCheckboxes');
                    if (this.value === 'selected') {
                        checkboxes.classList.add('active');
                    } else {
                        checkboxes.classList.remove('active');
                    }
                });
            });
        }

        // 生成版本复选框
        function generateVersionCheckboxes() {
            const container = document.getElementById('versionCheckboxList');
            container.innerHTML = '';

            allVersions.forEach((version, index) => {
                const checkbox = document.createElement('div');
                checkbox.className = 'version-checkbox';
                checkbox.innerHTML = `
                    <input type="checkbox" id="version_${version}" value="${version}">
                    <label for="version_${version}">${version}${index === 0 ? ' (最新)' : ''}</label>
                `;
                container.appendChild(checkbox);
            });
        }

        // 获取选中的版本
        function getSelectedVersions() {
            const selectedType = document.querySelector('input[name="versionSelection"]:checked').value;

            if (selectedType === 'all') {
                return { type: 'all', versions: [] };
            } else if (selectedType.startsWith('latest_')) {
                return { type: selectedType, versions: [] };
            } else if (selectedType === 'selected') {
                const selectedVersions = [];
                document.querySelectorAll('#versionCheckboxList input[type="checkbox"]:checked').forEach(cb => {
                    selectedVersions.push(cb.value);
                });
                return { type: 'selected', versions: selectedVersions };
            }

            return { type: 'latest_3', versions: [] };
        }

        // 执行高级搜索
        function performAdvancedSearch() {
            const inputQuery = document.getElementById('inputQuery').value.trim();
            const intentQuery = document.getElementById('intentQuery').value.trim();
            const valueQuery = document.getElementById('valueQuery').value.trim();

            // 检查是否至少有一个搜索条件
            if (!inputQuery && !intentQuery && !valueQuery) {
                alert('请至少输入一个搜索条件');
                return;
            }

            const versionSelection = getSelectedVersions();

            // 显示搜索进度
            document.getElementById('searchProgress').style.display = 'inline';

            const searchData = {
                input_query: inputQuery,
                intent_query: intentQuery,
                value_query: valueQuery,
                version_selection: versionSelection.type,
                selected_versions: versionSelection.versions
            };

            debugLog('执行搜索', searchData);

            fetch('/api/search/advanced', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(searchData)
            })
            .then(response => response.json())
            .then(data => {
                document.getElementById('searchProgress').style.display = 'none';
                debugLog('搜索结果', data);
                displayAdvancedSearchResults(data);
            })
            .catch(error => {
                document.getElementById('searchProgress').style.display = 'none';
                console.error('搜索错误:', error);
                alert('搜索过程中发生错误');
            });
        }

        // 显示高级搜索结果
        function displayAdvancedSearchResults(data) {
            const container = document.getElementById('advancedSearchResults');

            if (data.total_matches === 0) {
                container.innerHTML = '<div class="empty-state">没有找到匹配的结果</div>';
                return;
            }

            // 存储搜索结果数据供模态框使用
            window.searchResultsData = data;

            let html = `
                <div class="search-controls">
                    <div class="search-stats">
                        搜索了 ${data.total_versions_searched} 个版本，共找到 ${data.total_matches} 条匹配记录
                    </div>
                    <div class="expand-controls">
                        <button class="expand-btn" onclick="showAllResults()">查看全部结果</button>
                    </div>
                </div>
            `;

            data.results_by_version.forEach((versionGroup, index) => {
                html += `
                    <div class="version-group">
                        <div class="version-group-header">
                            <div>
                                <span>版本 ${versionGroup.version}</span>
                                <span class="version-stats"> - ${versionGroup.count} 条结果</span>
                            </div>
                            <button class="view-details-btn" onclick="showVersionDetails('${versionGroup.version}')">
                                查看详情
                            </button>
                        </div>
                    </div>
                `;
            });

            container.innerHTML = html;
        }

        // 存储当前搜索结果数据，用于编辑和删除操作
        let currentSearchResults = {};

        // 显示指定版本的详细结果
        function showVersionDetails(version) {
            const versionData = window.searchResultsData.results_by_version.find(v => v.version === version);
            if (!versionData) return;

            document.getElementById('modalTitle').textContent = `版本 ${version} - ${versionData.count} 条结果`;

            let modalHtml = `
                <div class="modal-stats">
                    版本：${version} | 匹配结果：${versionData.count} 条
                </div>
            `;

            // 清空当前搜索结果存储
            currentSearchResults = {};

            versionData.results.forEach((result, index) => {
                const resultId = `result_${version}_${index}`;
                currentSearchResults[resultId] = result;

                // 只有在缓冲版本活跃时才检查修改状态并显示标记
                const recordKey = `${result.file_path}:${result.line_number}`;
                const arrayKey = result.array_index !== null && result.array_index !== undefined ? 
                    `${recordKey}[${result.array_index}]` : recordKey;
                const isModified = bufferActive && (bufferChanges[arrayKey] || bufferChanges[recordKey]);

                modalHtml += `<div class="search-result ${isModified ? 'record-modified' : ''}">`;
                modalHtml += '<div class="search-result-header">';
                modalHtml += `<span>📁 ${result.file_path}`;
                if (result.array_index !== null && result.array_index !== undefined) {
                    modalHtml += ` [数组第${result.array_index + 1}个]`;
                }
                modalHtml += `</span>`;
                modalHtml += `<span>行 ${result.line_number}</span>`;
                modalHtml += '</div>';

                // 添加操作按钮
                modalHtml += '<div class="record-actions">';
                modalHtml += `<button class="record-action-btn edit-btn" onclick="editRecordById('${resultId}')">编辑</button>`;
                modalHtml += `<button class="record-action-btn delete-btn" onclick="deleteRecordById('${resultId}')">删除</button>`;
                modalHtml += '</div>';

                modalHtml += '<div class="record-content">';

                const inputContent = result.record.input || '';
                if (inputContent.trim()) {
                    modalHtml += `<div class="record-input"><strong>Input:</strong> ${escapeHtml(inputContent)}</div>`;
                } else {
                    modalHtml += `<div class="record-input empty-input"><strong>Input:</strong> [空白输入]</div>`;
                }

                if (result.record.output && result.record.output.length > 0) {
                    modalHtml += '<div class="record-output"><strong>Output:</strong> ';
                    result.record.output.forEach(out => {
                        modalHtml += `[Intent: ${escapeHtml(out.intent || '')}, Value: ${escapeHtml(out.value || '')}] `;
                    });
                    modalHtml += '</div>';
                } else {
                    modalHtml += '<div class="record-output"><strong>Output:</strong> [无输出]</div>';
                }

                // 只有在缓冲版本活跃且有修改时才显示修改标记
                if (isModified) {
                    modalHtml += '<div style="color: #e67e22; font-size: 11px; margin-top: 5px;">● 已修改</div>';
                }

                modalHtml += '</div>';
                modalHtml += '</div>';
            });

            document.getElementById('modalBody').innerHTML = modalHtml;
            updateModalButtons();
            document.getElementById('resultModal').classList.add('active');
        }

        // 显示所有结果
        function showAllResults() {
            if (!window.searchResultsData) return;

            const totalResults = window.searchResultsData.total_matches;
            document.getElementById('modalTitle').textContent = `所有搜索结果 - ${totalResults} 条`;

            let modalHtml = `
                <div class="modal-stats">
                    搜索了 ${window.searchResultsData.total_versions_searched} 个版本，共 ${totalResults} 条结果
                </div>
            `;

            // 清空当前搜索结果存储
            currentSearchResults = {};
            let globalIndex = 0;

            window.searchResultsData.results_by_version.forEach(versionGroup => {
                modalHtml += `<h4 style="margin: 20px 0 10px 0; color: #667eea; border-bottom: 1px solid #e0e0e0; padding-bottom: 5px;">版本 ${versionGroup.version} (${versionGroup.count} 条)</h4>`;

                versionGroup.results.forEach(result => {
                    const resultId = `result_all_${globalIndex}`;
                    currentSearchResults[resultId] = result;
                    globalIndex++;

                    // 只有在缓冲版本活跃时才检查修改状态并显示标记
                    const recordKey = `${result.file_path}:${result.line_number}`;
                    const arrayKey = result.array_index !== null && result.array_index !== undefined ? 
                        `${recordKey}[${result.array_index}]` : recordKey;
                    const isModified = bufferActive && (bufferChanges[arrayKey] || bufferChanges[recordKey]);

                    modalHtml += `<div class="search-result ${isModified ? 'record-modified' : ''}">`;
                    modalHtml += '<div class="search-result-header">';
                    modalHtml += `<span>📁 ${result.file_path}`;
                    if (result.array_index !== null && result.array_index !== undefined) {
                        modalHtml += ` [数组第${result.array_index + 1}个]`;
                    }
                    modalHtml += `</span>`;
                    modalHtml += `<span>行 ${result.line_number}</span>`;
                    modalHtml += '</div>';

                    // 添加操作按钮
                    modalHtml += '<div class="record-actions">';
                    modalHtml += `<button class="record-action-btn edit-btn" onclick="editRecordById('${resultId}')">编辑</button>`;
                    modalHtml += `<button class="record-action-btn delete-btn" onclick="deleteRecordById('${resultId}')">删除</button>`;
                    modalHtml += '</div>';

                    modalHtml += '<div class="record-content">';

                    const inputContent = result.record.input || '';
                    if (inputContent.trim()) {
                        modalHtml += `<div class="record-input"><strong>Input:</strong> ${escapeHtml(inputContent)}</div>`;
                    } else {
                        modalHtml += `<div class="record-input empty-input"><strong>Input:</strong> [空白输入]</div>`;
                    }

                    if (result.record.output && result.record.output.length > 0) {
                        modalHtml += '<div class="record-output"><strong>Output:</strong> ';
                        result.record.output.forEach(out => {
                            modalHtml += `[Intent: ${escapeHtml(out.intent || '')}, Value: ${escapeHtml(out.value || '')}] `;
                        });
                        modalHtml += '</div>';
                    } else {
                        modalHtml += '<div class="record-output"><strong>Output:</strong> [无输出]</div>';
                    }

                    // 只有在缓冲版本活跃且有修改时才显示修改标记
                    if (isModified) {
                        modalHtml += '<div style="color: #e67e22; font-size: 11px; margin-top: 5px;">● 已修改</div>';
                    }

                    modalHtml += '</div>';
                    modalHtml += '</div>';
                });
            });

            document.getElementById('modalBody').innerHTML = modalHtml;
            updateModalButtons();
            document.getElementById('resultModal').classList.add('active');
        }

        // 关闭结果模态框
        function closeResultModal() {
            // 检查是否有未保存的缓冲版本修改
            if (bufferActive && Object.keys(bufferChanges).length > 0) {
                if (confirm('您有未保存的修改，确定要关闭吗？\\n提示：修改不会丢失，您可以稍后继续编辑或保存。')) {
                    document.getElementById('resultModal').classList.remove('active');
                }
            } else {
                document.getElementById('resultModal').classList.remove('active');
            }
        }

        // 点击模态框外部关闭
        document.addEventListener('DOMContentLoaded', function() {
            const resultModal = document.getElementById('resultModal');
            const editModal = document.getElementById('editModal');

            if (resultModal) {
                resultModal.addEventListener('click', function(e) {
                    if (e.target === resultModal) {
                        closeResultModal();
                    }
                });
            }

            if (editModal) {
                editModal.addEventListener('click', function(e) {
                    if (e.target === editModal) {
                        closeEditModal();
                    }
                });
            }
        });

        // 按ESC键关闭模态框
        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') {
                closeResultModal();
                closeEditModal();
            }
        });

        // 清空搜索字段
        function clearSearchFields() {
            document.getElementById('inputQuery').value = '';
            document.getElementById('intentQuery').value = '';
            document.getElementById('valueQuery').value = '';
            document.getElementById('advancedSearchResults').innerHTML = '';

            // 重置版本选择
            document.getElementById('latest3').checked = true;
            document.getElementById('versionCheckboxes').classList.remove('active');

            // 取消所有版本复选框的选择
            document.querySelectorAll('#versionCheckboxList input[type="checkbox"]').forEach(cb => {
                cb.checked = false;
            });
        }

        // 增强编辑区域
        function enhanceEditArea() {
            const editContent = document.getElementById('editContent');

            // 添加输入提示
            editContent.addEventListener('input', function() {
                const lines = this.value.split('\\n');
                const lineCount = lines.filter(line => line.trim()).length;

                // 更新状态提示
                const statusDiv = document.getElementById('editStatus');
                statusDiv.textContent = `当前有效行数: ${lineCount}`;
            });
        }

        // 加载系统状态
        function loadStatus() {
            fetch('/api/status')
                .then(response => response.json())
                .then(data => {
                    baseDir = data.base_dir;
                    document.getElementById('statusInfo').innerHTML = 
                        `基础目录: ${data.base_dir} | 版本数: ${data.total_versions} | 最新: ${data.latest_version || '无'}`;

                    // 更新编辑会话状态
                    updateEditSessionStatus(data.edit_session);

                    // 更新缓冲版本状态
                    updateBufferStatus();
                });
        }

        // 更新编辑会话状态显示
        function updateEditSessionStatus(sessionStatus) {
            editSessionActive = sessionStatus.active;
            currentEditVersion = sessionStatus.current_version;

            const sessionStatusDiv = document.getElementById('editSessionStatus');
            const sessionInfoDiv = document.getElementById('editSessionInfo');
            const saveBtn = document.getElementById('saveBtn');
            const uploadBtn = document.getElementById('uploadBtn');
            const saveButtonText = document.getElementById('saveButtonText');

            // 更新按钮状态
            document.getElementById('startEditBtn').disabled = editSessionActive;
            document.getElementById('endEditBtn').disabled = !editSessionActive;
            saveBtn.disabled = !editSessionActive || !currentFile;
            uploadBtn.disabled = !editSessionActive || !currentFile;

            if (editSessionActive) {
                sessionStatusDiv.style.display = 'block';
                sessionStatusDiv.className = 'edit-session-status active';
                sessionStatusDiv.textContent = `编辑会话活跃: 版本 ${currentEditVersion}`;

                sessionInfoDiv.innerHTML = `
                    <strong>当前编辑版本:</strong> ${currentEditVersion}<br>
                    所有保存操作都会直接修改此版本中的文件。
                `;

                saveButtonText.textContent = currentFile ? '保存到当前编辑版本' : '请先选择文件';
            } else {
                sessionStatusDiv.style.display = 'none';
                sessionInfoDiv.textContent = '编辑会话未启动。开始编辑会话将立即创建新版本，所有编辑操作都在该版本中进行。';
                saveButtonText.textContent = '请先开始编辑会话';
            }
        }

        // 开始编辑会话
        function startEditSession() {
            if (!currentVersion) {
                alert('请先选择一个版本作为基础版本');
                return;
            }

            if (confirm(`确定要基于版本 ${currentVersion} 创建新的编辑版本吗？`)) {
                fetch('/api/edit/start', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({base_version: currentVersion})
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        alert(`编辑会话已启动，新版本: ${data.new_version}`);
                        loadStatus(); // 刷新状态
                        loadVersions(); // 刷新版本列表
                    } else {
                        alert('启动编辑会话失败: ' + data.error);
                    }
                });
            }
        }

        // 结束编辑会话
        function endEditSession() {
            if (confirm('确定要结束当前编辑会话吗？')) {
                fetch('/api/edit/end', {
                    method: 'POST'
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        alert(`编辑会话已结束，版本 ${data.completed_version} 编辑完成`);
                        loadStatus();
                    } else {
                        alert('结束编辑会话失败: ' + data.error);
                    }
                });
            }
        }

        // 加载版本列表
        function loadVersions() {
            fetch('/api/versions')
                .then(response => response.json())
                .then(data => {
                    allVersions = data.versions;
                    const select = document.getElementById('versionSelect');
                    select.innerHTML = '';

                    if (data.versions.length === 0) {
                        select.innerHTML = '<option value="">无版本</option>';
                        return;
                    }

                    data.versions.forEach((version, index) => {
                        const option = document.createElement('option');
                        option.value = version;
                        option.textContent = version + (index === 0 ? ' (最新)' : '');
                        select.appendChild(option);
                    });

                    // 如果已经有设置的当前版本，优先选择它，否则选择最新版本
                    if (currentVersion && data.versions.includes(currentVersion)) {
                        select.value = currentVersion;
                    } else {
                        currentVersion = data.versions[0];
                        select.value = currentVersion;
                    }

                    loadVersion();

                    // 生成版本复选框
                    generateVersionCheckboxes();
                })
                .catch(error => {
                    console.error('加载版本列表失败:', error);
                });
        }

        // 加载版本目录结构
        function loadVersion() {
            currentVersion = document.getElementById('versionSelect').value;
            if (!currentVersion) return;

            fetch(`/api/version/${currentVersion}/structure`)
                .then(response => response.json())
                .then(data => {
                    renderTree(data);
                });
        }

        // 渲染目录树
        function renderTree(node, container = null, level = 0) {
            if (!container) {
                container = document.getElementById('treePanel');
                container.innerHTML = '';
            }

            if (node.children && node.children.length > 0) {
                node.children.forEach(child => {
                    const item = document.createElement('div');
                    item.style.paddingLeft = `${level * 15}px`;

                    if (child.type === 'directory') {
                        item.className = 'tree-item tree-folder';
                        item.innerHTML = `📁 ${child.name}`;
                        container.appendChild(item);
                        renderTree(child, container, level + 1);
                    } else if (child.type === 'file') {
                        item.className = 'tree-item tree-file';
                        item.innerHTML = `📄 ${child.name} (${child.record_count} 条)`;
                        item.onclick = () => loadFileContent(child.path);
                        container.appendChild(item);
                    }
                });
            }
        }

        // 加载文件内容 - 改进版
        function loadFileContent(filePath) {
            currentFile = filePath;
            document.getElementById('editingFile').textContent = filePath;

            fetch(`/api/version/${currentVersion}/file/${encodeURIComponent(filePath)}`)
                .then(response => response.json())
                .then(data => {
                    const panel = document.getElementById('contentPanel');

                    if (data.error) {
                        panel.innerHTML = `<div class="empty-state">错误: ${data.error}</div>`;
                        return;
                    }

                    let html = `<h3>📄 ${data.file_path}</h3>`;
                    html += `<p style="margin: 10px 0; color: #666;">共 ${data.total_records} 条记录</p>`;
                    html += '<div style="max-height: 500px; overflow-y: auto;">';

                    data.records.forEach(record => {
                        html += '<div class="record-item">';
                        html += `<div class="record-header">`;
                        html += `<span>行 ${record.line_number}`;
                        if (record.array_index !== null && record.array_index !== undefined) {
                            html += ` [数组第${record.array_index + 1}个]`;
                        }
                        if (record.original_format) {
                            html += ` (${record.original_format === 'array' ? '数组格式' : '对象格式'})`;
                        }
                        html += `</span>`;
                        html += '</div>';
                        html += '<div class="record-content">';

                        if (record.data) {
                            // 显示完整的Input内容，如果为空则显示提示
                            const inputContent = record.data.input || '';
                            if (inputContent.trim()) {
                                html += `<div class="record-input"><strong>Input:</strong> ${escapeHtml(inputContent)}</div>`;
                            } else {
                                html += `<div class="record-input empty-input"><strong>Input:</strong> [空白输入]</div>`;
                            }

                            if (record.data.output && record.data.output.length > 0) {
                                html += '<div class="record-output"><strong>Output:</strong> ';
                                record.data.output.forEach(out => {
                                    html += `[Intent: ${escapeHtml(out.intent || '')}, Value: ${escapeHtml(out.value || '')}] `;
                                });
                                html += '</div>';
                            } else {
                                html += '<div class="record-output"><strong>Output:</strong> [无输出]</div>';
                            }
                        } else if (record.error) {
                            html += `<div style="color: red;">错误: ${record.error}</div>`;
                            html += `<div>原始数据: ${escapeHtml(record.raw)}</div>`;
                        }

                        html += '</div>';
                        html += '</div>';
                    });

                    html += '</div>';
                    panel.innerHTML = html;

                    // 更新编辑区域 - 改进格式显示
                    updateEditArea(data.records);
                });
        }

        // 更新编辑区域
        function updateEditArea(records) {
            const editContent = document.getElementById('editContent');

            // 创建带行号的内容显示
            let content = '';

            // 按行号分组记录（因为一行可能包含数组中的多个对象）
            const lineGroups = {};
            records.forEach(record => {
                if (record.data) {
                    if (!lineGroups[record.line_number]) {
                        lineGroups[record.line_number] = [];
                    }
                    lineGroups[record.line_number].push(record);
                }
            });

            // 生成编辑内容
            Object.keys(lineGroups).sort((a, b) => parseInt(a) - parseInt(b)).forEach(lineNum => {
                const lineRecords = lineGroups[lineNum];

                if (lineRecords.length === 1 && lineRecords[0].original_format === 'object') {
                    // 单个对象格式
                    const jsonString = JSON.stringify(lineRecords[0].data, null, 0);
                    content += `${lineNum}: ${jsonString}\n`;
                } else {
                    // 数组格式
                    const arrayData = lineRecords.map(r => r.data);
                    const jsonString = JSON.stringify(arrayData, null, 0);
                    content += `${lineNum}: ${jsonString}\n`;
                }
            });

            editContent.value = content;

            // 触发状态更新
            editContent.dispatchEvent(new Event('input'));
        }

        // 搜索历史版本
        function searchHistory() {
            const query = document.getElementById('historySearch').value;
            if (!query) return;

            fetch('/api/record/history', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({input_text: query})
            })
            .then(response => response.json())
            .then(data => {
                const container = document.getElementById('historyResults');

                if (data.history.length === 0) {
                    container.innerHTML = '<div class="empty-state">没有找到历史版本</div>';
                    return;
                }

                let html = `<h4>找到 ${data.history.length} 个历史版本:</h4>`;

                data.history.forEach(item => {
                    html += '<div class="search-result">';
                    html += '<div class="search-result-header">';
                    html += `<span>版本: ${item.version} | 文件: ${item.file_path}</span>`;
                    html += '</div>';
                    html += '<div class="record-content">';

                    const inputContent = item.record.input || '';
                    if (inputContent.trim()) {
                        html += `<div class="record-input"><strong>Input:</strong> ${escapeHtml(inputContent)}</div>`;
                    } else {
                        html += `<div class="record-input empty-input"><strong>Input:</strong> [空白输入]</div>`;
                    }

                    if (item.record.output && item.record.output.length > 0) {
                        html += '<div class="record-output"><strong>Output:</strong> ';
                        item.record.output.forEach(out => {
                            html += `[Intent: ${escapeHtml(out.intent || '')}, Value: ${escapeHtml(out.value || '')}] `;
                        });
                        html += '</div>';
                    } else {
                        html += '<div class="record-output"><strong>Output:</strong> [无输出]</div>';
                    }
                    html += '</div>';
                    html += '</div>';
                });

                container.innerHTML = html;
            });
        }

        // 创建新版本
        function createNewVersion() {
            if (confirm('确定要基于当前版本创建新版本吗？')) {
                fetch('/api/version/create', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({source_version: currentVersion})
                })
                .then(response => response.json())
                .then(data => {
                    alert('新版本创建成功: ' + data.new_version);
                    loadStatus();
                    loadVersions();
                });
            }
        }

        // 更新编辑区域以反映文件选择状态
        function updateEditButtons() {
            const saveBtn = document.getElementById('saveBtn');
            const uploadBtn = document.getElementById('uploadBtn');
            const saveButtonText = document.getElementById('saveButtonText');

            if (editSessionActive && currentFile) {
                saveBtn.disabled = false;
                uploadBtn.disabled = false;
                saveButtonText.textContent = '保存到当前编辑版本';
            } else if (editSessionActive && !currentFile) {
                saveBtn.disabled = true;
                uploadBtn.disabled = true;
                saveButtonText.textContent = '请先选择文件';
            } else {
                saveBtn.disabled = true;
                uploadBtn.disabled = true;
                saveButtonText.textContent = '请先开始编辑会话';
            }
        }

        // 保存更改 - 编辑会话模式
        function saveChanges() {
            if (!editSessionActive) {
                alert('请先开始编辑会话');
                return;
            }

            if (!currentFile) {
                alert('请先选择要编辑的文件');
                return;
            }

            const content = document.getElementById('editContent').value;
            const operation = document.getElementById('operationType').value;

            if (!content.trim()) {
                alert('请输入要保存的内容');
                return;
            }

            try {
                const lines = content.trim().split('\\n');
                const records = [];

                lines.forEach((line, index) => {
                    line = line.trim();
                    if (!line) return;

                    // 检查是否有行号前缀
                    if (line.match(/^\\d+:\\s*/)) {
                        // 提取行号和JSON内容
                        const colonIndex = line.indexOf(':');
                        const lineNumber = parseInt(line.substring(0, colonIndex));
                        const jsonContent = line.substring(colonIndex + 1).trim();

                        try {
                            const recordData = JSON.parse(jsonContent);
                            records.push({
                                line_number: lineNumber,
                                data: recordData
                            });
                        } catch (e) {
                            throw new Error(`第${index + 1}行JSON格式错误: ${e.message}`);
                        }
                    } else {
                        // 没有行号前缀，直接解析JSON
                        try {
                            const recordData = JSON.parse(line);
                            records.push({
                                data: recordData
                            });
                        } catch (e) {
                            throw new Error(`第${index + 1}行JSON格式错误: ${e.message}`);
                        }
                    }
                });

                // 准备更新数据
                const updateData = {
                    operation: operation
                };

                if (operation === 'modify') {
                    updateData.records = records;
                } else {
                    updateData.records = records.map(r => r.data);
                }

                // 保存到当前编辑版本
                fetch('/api/edit/file/' + encodeURIComponent(currentFile) + '/update', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(updateData)
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        alert(`文件已保存到版本 ${currentEditVersion}`);
                        // 刷新文件内容显示
                        if (currentEditVersion) {
                            loadFileContent(currentFile, currentEditVersion);
                        }
                    } else {
                        alert('保存失败: ' + (data.error || '未知错误'));
                    }
                });
            } catch (e) {
                alert('数据格式错误: ' + e.message);
            }
        }

        // 上传文件 - 改进版
        function uploadFile() {
            const fileInput = document.getElementById('fileUpload');
            const file = fileInput.files[0];

            if (!file) {
                alert('请选择文件');
                return;
            }

            if (!currentFile) {
                alert('请先选择要替换的文件');
                return;
            }

            const reader = new FileReader();
            reader.onload = function(e) {
                const content = e.target.result;
                const lines = content.trim().split('\\n');

                // 为每行添加行号
                let numberedContent = '';
                lines.forEach((line, index) => {
                    if (line.trim()) {
                        numberedContent += `${index + 1}: ${line.trim()}\\n`;
                    }
                });

                document.getElementById('editContent').value = numberedContent;
                document.getElementById('operationType').value = 'replace';

                // 触发状态更新
                document.getElementById('editContent').dispatchEvent(new Event('input'));

                alert('文件已加载并添加行号，点击"保存更改"来创建新版本');
            };
            reader.readAsText(file);
        }

        // 切换标签
        function switchTab(tabName) {
            document.querySelectorAll('.tab-button').forEach(btn => {
                btn.classList.remove('active');
            });
            document.querySelectorAll('.tab-content').forEach(content => {
                content.classList.remove('active');
            });

            event.target.classList.add('active');
            document.getElementById(tabName + 'Tab').classList.add('active');
        }

        // 清空编辑
        function clearEdit() {
            document.getElementById('editContent').value = '';
            document.getElementById('editStatus').textContent = '当前有效行数: 0';
        }
    </script>
</body>
</html>
'''

# Flask应用
app = Flask(__name__)
CORS(app)

# 全局管理器实例
manager = DatasetVersionManager()


# 路由定义
@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route('/api/status')
def get_status():
    versions = manager.get_all_versions()
    edit_status = manager.get_edit_session_status()
    return jsonify({
        'base_dir': str(manager.base_dir),
        'total_versions': len(versions),
        'latest_version': versions[0] if versions else None,
        'edit_session': edit_status
    })


@app.route('/api/versions')
def get_versions():
    return jsonify({'versions': manager.get_all_versions()})


@app.route('/api/version/<version>/structure')
def get_version_structure(version):
    structure = manager.get_directory_structure(version)
    return jsonify(structure)


@app.route('/api/version/<version>/file/<path:file_path>')
def get_file_content(version, file_path):
    content = manager.get_file_content(version, file_path)
    return jsonify(content)


# ==================== 缓冲版本管理路由 ====================

@app.route('/api/buffer/status')
def get_buffer_status():
    """获取缓冲版本状态"""
    status = manager.get_buffer_status()
    return jsonify(status)


@app.route('/api/buffer/create', methods=['POST'])
def create_buffer_version():
    """创建缓冲版本"""
    data = request.get_json()
    base_version = data.get('base_version')
    result = manager.create_buffer_version(base_version)
    return jsonify(result)


@app.route('/api/buffer/save', methods=['POST'])
def save_buffer_version():
    """保存缓冲版本为正式版本"""
    data = request.get_json() or {}
    final_version_name = data.get('final_version_name')
    result = manager.save_buffer_version(final_version_name)
    return jsonify(result)


@app.route('/api/buffer/discard', methods=['POST'])
def discard_buffer_version():
    """丢弃缓冲版本"""
    result = manager.discard_buffer_version()
    return jsonify(result)


@app.route('/api/buffer/record/update', methods=['POST'])
def update_record_in_buffer():
    """在缓冲版本中更新记录"""
    data = request.get_json()
    file_path = data.get('file_path')
    line_number = data.get('line_number')
    array_index = data.get('array_index')
    new_record = data.get('new_record')

    result = manager.update_record_in_buffer(file_path, line_number, array_index, new_record)
    return jsonify(result)


@app.route('/api/buffer/record/delete', methods=['POST'])
def delete_record_in_buffer():
    """在缓冲版本中删除记录"""
    data = request.get_json()
    file_path = data.get('file_path')
    line_number = data.get('line_number')
    array_index = data.get('array_index')

    result = manager.delete_record_in_buffer(file_path, line_number, array_index)
    return jsonify(result)


# ==================== 编辑会话相关路由 ====================

@app.route('/api/edit/start', methods=['POST'])
def start_edit_session():
    data = request.get_json()
    base_version = data.get('base_version')
    result = manager.start_edit_session(base_version)
    return jsonify(result)


@app.route('/api/edit/end', methods=['POST'])
def end_edit_session():
    result = manager.end_edit_session()
    return jsonify(result)


@app.route('/api/edit/status')
def get_edit_session_status():
    status = manager.get_edit_session_status()
    return jsonify(status)


@app.route('/api/edit/file/<path:file_path>/update', methods=['POST'])
def update_current_version_file(file_path):
    """在当前编辑版本中更新文件"""
    data = request.get_json()
    records = data.get('records', [])
    operation = data.get('operation', 'replace')

    # 验证数据格式
    if operation != 'modify':
        validation = manager.validate_jsonl_data(records)
        if not validation['valid']:
            return jsonify({
                'success': False,
                'error': 'Data validation failed',
                'validation_errors': validation['errors'],
                'validation_warnings': validation['warnings']
            })

    result = manager.update_current_version_file(file_path, records, operation)
    return jsonify(result)


# ==================== 高级搜索路由 ====================

@app.route('/api/search/advanced', methods=['POST'])
def advanced_search():
    """高级组合搜索API"""
    data = request.get_json()

    input_query = data.get('input_query', '')
    intent_query = data.get('intent_query', '')
    value_query = data.get('value_query', '')
    version_selection = data.get('version_selection', 'latest_3')
    selected_versions = data.get('selected_versions', [])

    result = manager.advanced_search(
        input_query=input_query,
        intent_query=intent_query,
        value_query=value_query,
        version_selection=version_selection,
        selected_versions=selected_versions
    )

    return jsonify(result)


# ==================== 原有路由（保留兼容性） ====================

@app.route('/api/version/<version>/file/<path:file_path>/update', methods=['POST'])
def update_file_route(version, file_path):
    data = request.get_json()
    records = data.get('records', [])
    operation = data.get('operation', 'replace')

    # 验证数据格式
    if operation != 'modify':
        validation = manager.validate_jsonl_data(records)
        if not validation['valid']:
            return jsonify({
                'success': False,
                'error': 'Data validation failed',
                'validation_errors': validation['errors'],
                'validation_warnings': validation['warnings']
            })

    result = manager.update_file(version, file_path, records, operation)
    return jsonify(result)


@app.route('/api/version/<version>/file/<path:file_path>/validate', methods=['POST'])
def validate_file_data(version, file_path):
    """验证文件数据的API端点"""
    data = request.get_json()
    records = data.get('records', [])

    validation = manager.validate_jsonl_data(records)
    return jsonify(validation)


@app.route('/api/version/create', methods=['POST'])
def create_version():
    data = request.get_json()
    source_version = data.get('source_version')
    new_version = manager.create_new_version(source_version)
    return jsonify({'new_version': new_version})


@app.route('/api/search/input', methods=['POST'])
def search_by_input():
    data = request.get_json()
    query = data.get('query', '')
    results = manager.search_by_input(query)
    return jsonify({'results': results})


@app.route('/api/search/intent', methods=['POST'])
def search_by_intent():
    data = request.get_json()
    query = data.get('query', '')
    results = manager.search_by_intent(query)
    return jsonify({'results': results})


@app.route('/api/record/history', methods=['POST'])
def get_record_history():
    data = request.get_json()
    input_text = data.get('input_text', '')
    history = manager.get_record_history(input_text)
    return jsonify({'history': history})


def open_browser():
    """延迟打开浏览器"""
    time.sleep(1.5)
    webbrowser.open('http://localhost:5000')


if __name__ == "__main__":
    print("\n" + "=" * 80)
    print("数据集版本管理系统 - 修复版")
    print("=" * 80)
    print(f"基础目录: {manager.base_dir}")
    print("系统功能:")
    print("  ✓ 版本浏览和管理")
    print("  ✓ 高级组合搜索（Input + Intent + Value）")
    print("  ✓ 数值匹配支持（45、4°、4%、-10、+10等）")
    print("  ✓ 灵活的版本选择（最新N个、所有、指定版本）")
    print("  ✓ 按版本分组的搜索结果")
    print("  ✓ 查看记录历史版本")
    print("  ✓ 编辑和更新数据")
    print("  ✓ 创建新版本")
    print("  ✓ 修复空白Input显示问题")
    print("  ✓ 编辑区域行号显示")
    print("  🆕 自动缓冲版本机制 - 点击编辑/删除时自动创建")
    print("  🆕 可视化记录编辑器 - 直观的Input/Output编辑")
    print("  🆕 搜索结果直接修改 - 编辑和删除按钮始终可用")
    print("  🆕 记录修改跟踪 - 实时显示修改状态")
    print("  🆕 集成操作界面 - 在搜索结果模态框中直接保存/放弃")
    print("  🔧 修复保存不了的问题 - 前后端状态同步")
    print("  🔧 头部保存按钮 - 防止误操作删除搜索框")
    print("-" * 80)
    print("🔧 修复内容:")
    print("  1. 修复前端 bufferChanges 和后端 buffer_changes 不同步")
    print("  2. 添加详细调试日志，便于排查问题")
    print("  3. 在头部缓冲版本状态旁增加保存按钮")
    print("  4. 改进状态同步机制，确保编辑/删除后立即同步")
    print("  5. 保存后自动刷新搜索结果到新版本")
    print("-" * 80)
    print("🔧 新的工作流程:")
    print("  1. 执行搜索 -> 2. 点击编辑/删除（自动创建缓冲版本）")
    print("  3. 在搜索结果页面或头部状态栏直接保存修改")
    print("  4. 系统自动刷新到新版本，所有修改生效")
    print("-" * 80)
    print("访问地址: http://localhost:5000")
    print("正在启动服务器并打开浏览器...")
    print("按 Ctrl+C 退出")
    print("=" * 80 + "\n")

    # 在新线程中打开浏览器
    threading.Thread(target=open_browser).start()

    # 启动Flask服务
    app.run(debug=False, host='0.0.0.0', port=5000)
