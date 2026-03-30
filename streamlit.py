import streamlit as st
import os
import subprocess 
import json
import sys
import io
from contextlib import redirect_stdout, redirect_stderr
from typing import Dict, Any
import threading
import time

# =================================================================
# 导入您改造后的核心函数 - 使用您提供的文件名进行导入
# =================================================================
try:
    # 注意: 这里的导入假设您的文件名和函数名保持不变
    from scirpts.run_fal_nano_task import run_fal_task 
    from scirpts.run_fal_nanopro_task import run_fal_nanopro_task
    from scirpts.run_fal_flux2_task import run_fal_flux2_task
    from scirpts.run_fal_qwen_task import run_fal_qwen_task
    from scirpts.run_meshy_task import run_meshy_single_task # 仍使用 single task 函数名，但文件名为 run_meshy_task.py
    from scirpts.run_tripo_task import run_tripo_task
    from scirpts.run_feishu_upload import run_feishu_upload 
    # run_blender_import_task.py 文件不需要导入函数，因为我们通过命令行调用
except ImportError as e:
    st.error(f"导入核心API模块失败: {e}. 请检查文件名是否与图片所示一致（run_fal_nano_task.py, run_fal_nanopro_task.py, run_fal_flux2_task.py, run_fal_qwen_task.py, run_meshy_task.py, run_feishu_upload.py）。")
    st.stop()


# =================================================================
# 核心工作流函数：串联所有任务
# =================================================================

def run_full_workflow(config: Dict[str, Any]):
    """
    按顺序执行整个自动化工作流：Fal -> Meshy -> Blender -> Feishu
    """
    st.header("🔄 自动化工作流执行中...")
    st.code(f"工作流开始于: {config['GENERAL']['INPUT_FOLDER']}")

    # ----------------------------------------------------
    # 步骤 1: Fal 图像编辑 (支持多种模型)
    # ----------------------------------------------------
    if config['FLOW']['RUN_FAL']:
        fal_model = config['FAL'].get('MODEL', 'nano')
        model_names = {
            'nano': 'Nano',
            'nanopro': 'Nano Banana Pro',
            'flux2': 'Flux 2',
            'qwen': 'Qwen'
        }
        model_name = model_names.get(fal_model, 'Nano')
        st.subheader(f"1. Fal/{model_name} 图像编辑 (via run_fal_{fal_model}_task.py)")
        
        # 创建进度显示容器
        progress_container = st.container()
        status_container = st.container()
        error_container = st.container()
        
        with status_container:
            status_placeholder = st.status("🔄 正在初始化任务...", expanded=True)
        
        with progress_container:
            st.markdown("### 📊 处理进度")
            progress_bar = st.progress(0)
            progress_text = st.empty()
            stats_col1, stats_col2, stats_col3 = st.columns(3)
            
            with stats_col1:
                total_placeholder = st.metric("总图片数", "计算中...")
            with stats_col2:
                success_placeholder = st.metric("成功", "0", delta="0")
            with stats_col3:
                failed_placeholder = st.metric("失败", "0", delta="0")
        
        try:
            # 创建实时日志显示区域
            log_placeholder = st.empty()
            log_container = log_placeholder.container()
            
            with status_placeholder:
                st.write("📥 正在连接 Google Drive...")
                st.write("🔍 正在获取图片列表...")
                st.write("🚀 开始处理图片...")
            
            # 用于存储实时日志和进度信息
            log_messages = []
            current_progress = {"current": 0, "total": 0, "success": 0, "failed": 0}
            error_list = []
            log_lock = threading.Lock()
            
            def update_log(message):
                import re
                with log_lock:
                    log_messages.append(message)
                    # 只保留最近50条日志
                    if len(log_messages) > 50:
                        log_messages.pop(0)
                    
                    # 解析进度信息
                    if "找到" in message and "张图片" in message:
                        # 提取总图片数
                        match = re.search(r'找到\s*(\d+)\s*张图片', message)
                        if match:
                            current_progress["total"] = int(match.group(1))
                    
                    # 解析成功/失败信息
                    if message.startswith("✅"):
                        current_progress["success"] += 1
                        current_progress["current"] += 1
                    elif message.startswith("❌") or "Failed" in message or "失败" in message:
                        current_progress["failed"] += 1
                        current_progress["current"] += 1
                        # 提取文件名
                        filename_match = re.search(r'([^:→❌\s]+(?:\.[a-zA-Z]+)?)', message)
                        if filename_match:
                            error_list.append({
                                "filename": filename_match.group(1).strip(),
                                "error": message,
                                "type": "超时" if "timeout" in message.lower() or "超时" in message else "其他错误"
                            })
                    elif "⏱️" in message or "超时" in message or "timeout" in message.lower():
                        current_progress["failed"] += 1
                        current_progress["current"] += 1
                        filename_match = re.search(r'([^:→⏱️\s]+(?:\.[a-zA-Z]+)?)', message)
                        if filename_match:
                            error_list.append({
                                "filename": filename_match.group(1).strip(),
                                "error": message,
                                "type": "超时"
                            })
            
            # 创建一个包装函数来捕获输出
            def run_with_logging():
                # 捕获标准输出
                old_stdout = sys.stdout
                old_stderr = sys.stderr
                
                class StreamToLog:
                    def __init__(self, callback):
                        self.callback = callback
                        self.buffer = ""
                    
                    def write(self, text):
                        self.buffer += text
                        if '\n' in self.buffer:
                            lines = self.buffer.split('\n')
                            self.buffer = lines[-1]
                            for line in lines[:-1]:
                                if line.strip():
                                    self.callback(line.strip())
                    
                    def flush(self):
                        if self.buffer.strip():
                            self.callback(self.buffer.strip())
                            self.buffer = ""
                
                sys.stdout = StreamToLog(update_log)
                sys.stderr = StreamToLog(update_log)
                
                try:
                    fal_model = config['FAL'].get('MODEL', 'nano')
                    if fal_model == 'nano':
                        result = run_fal_task(
                            fal_api_key=config['FAL']['API_KEY'],
                            gdrive_folder_id=config['FAL']['GDRIVE_ID'],
                            output_dir=config['FAL']['OUTPUT_DIR'],
                            prompt_text=config['FAL']['PROMPT'],
                            aspect_ratio=config['FAL']['ASPECT_RATIO'],
                            credentials_file=config['FAL']['GDRIVE_CRED_PATH'],
                            num_input_images=config['FAL'].get('NUM_INPUT_IMAGES', 1)
                        )
                    elif fal_model == 'nanopro':
                        result = run_fal_nanopro_task(
                            fal_api_key=config['FAL']['API_KEY'],
                            gdrive_folder_id=config['FAL']['GDRIVE_ID'],
                            output_dir=config['FAL']['OUTPUT_DIR'],
                            prompt_text=config['FAL']['PROMPT'],
                            aspect_ratio=config['FAL']['ASPECT_RATIO'],
                            credentials_file=config['FAL']['GDRIVE_CRED_PATH'],
                            num_input_images=config['FAL'].get('NUM_INPUT_IMAGES', 1),
                            num_images=config['FAL'].get('NUM_IMAGES', 1),
                            resolution=config['FAL'].get('RESOLUTION', "1K"),
                            output_format=config['FAL'].get('OUTPUT_FORMAT', "png")
                        )
                    elif fal_model == 'flux2':
                        result = run_fal_flux2_task(
                            fal_api_key=config['FAL']['API_KEY'],
                            gdrive_folder_id=config['FAL']['GDRIVE_ID'],
                            output_dir=config['FAL']['OUTPUT_DIR'],
                            prompt_text=config['FAL']['PROMPT'],
                            credentials_file=config['FAL']['GDRIVE_CRED_PATH'],
                            num_inference_steps=config['FAL'].get('NUM_INFERENCE_STEPS', 28),
                            guidance_scale=config['FAL'].get('GUIDANCE_SCALE', 2.5)
                        )
                    elif fal_model == 'qwen':
                        result = run_fal_qwen_task(
                            fal_api_key=config['FAL']['API_KEY'],
                            gdrive_folder_id=config['FAL']['GDRIVE_ID'],
                            output_dir=config['FAL']['OUTPUT_DIR'],
                            prompt_text=config['FAL']['PROMPT'],
                            credentials_file=config['FAL']['GDRIVE_CRED_PATH'],
                            negative_prompt=config['FAL'].get('NEGATIVE_PROMPT', "realism"),
                            strength=config['FAL'].get('STRENGTH', 0.94),
                            guidance_scale=config['FAL'].get('GUIDANCE_SCALE', 4.0),
                            num_inference_steps=config['FAL'].get('NUM_INFERENCE_STEPS', 30),
                            image_width=config['FAL'].get('IMAGE_WIDTH', 768),
                            image_height=config['FAL'].get('IMAGE_HEIGHT', 1024),
                            output_format=config['FAL'].get('OUTPUT_FORMAT', "png")
                        )
                    else:
                        raise ValueError(f"不支持的 Fal 模型: {fal_model}")
                    return result
                finally:
                    sys.stdout = old_stdout
                    sys.stderr = old_stderr
            
            # 执行任务（使用 spinner 显示处理中状态）
            with st.spinner("🔄 正在处理图片，请稍候..."):
                fal_result = run_with_logging()
            
            # 从日志中提取最终进度信息
            with log_lock:
                # 如果还没有获取到总数，尝试从结果中获取
                if current_progress["total"] == 0:
                    total_count = fal_result.get('success_count', 0) + fal_result.get('failure_count', 0)
                    if total_count > 0:
                        current_progress["total"] = total_count
                        current_progress["current"] = total_count
                        current_progress["success"] = fal_result.get('success_count', 0)
                        current_progress["failed"] = fal_result.get('failure_count', 0)
            
            # 更新最终状态和进度显示
            total_count = fal_result.get('success_count', 0) + fal_result.get('failure_count', 0)
            success_count = fal_result.get('success_count', 0)
            failure_count = fal_result.get('failure_count', 0)
            
            # 使用从日志解析的进度，如果没有则使用结果
            with log_lock:
                if current_progress["total"] > 0:
                    total_count = current_progress["total"]
                    success_count = current_progress["success"]
                    failure_count = current_progress["failed"]
            
            if total_count > 0:
                progress = 1.0
                progress_bar.progress(progress)
                progress_text.markdown(
                    f"**当前进度:** 第 {total_count}/{total_count} 张图片已完成 (100%)"
                )
                
                total_placeholder.metric("总图片数", str(total_count))
                success_placeholder.metric("成功", str(success_count), delta=f"+{success_count}")
                failed_placeholder.metric("失败", str(failure_count), delta=f"-{failure_count}" if failure_count > 0 else None)
            else:
                progress_bar.progress(1.0)
                progress_text.markdown("**进度:** 任务完成")
            
            with status_placeholder:
                st.write("✅ 任务执行完成！")
                
                # 显示进程流程图
                st.markdown("### 🔄 处理流程图")
                process_steps = [
                    ("📥", "从 Google Drive 获取图片", "✅ 已完成"),
                    ("🔄", "调用 Fal API 进行图像编辑", "✅ 已完成"),
                    ("💾", "下载并保存处理后的图片", "✅ 已完成")
                ]
                
                # 使用列布局显示流程
                for i, (icon, step, status) in enumerate(process_steps, 1):
                    col1, col2, col3 = st.columns([1, 10, 3])
                    with col1:
                        st.markdown(f"### {icon}")
                    with col2:
                        st.markdown(f"**步骤 {i}:** {step}")
                    with col3:
                        st.success(status)
                    if i < len(process_steps):
                        st.markdown("⬇️")
            
            # 在错误容器中显示详细信息
            with error_container:
                if failure_count > 0 or len(error_list) > 0:
                    st.markdown("### ❌ 错误详情")
                    error_expander = st.expander(f"查看 {failure_count} 个失败任务详情", expanded=True)
                    with error_expander:
                        st.warning(f"⚠️ 共有 **{failure_count}** 张图片处理失败")
                        
                        # 显示错误列表
                        if error_list:
                            # 按错误类型分组
                            timeout_errors = [e for e in error_list if e["type"] == "超时"]
                            other_errors = [e for e in error_list if e["type"] != "超时"]
                            
                            if timeout_errors:
                                st.markdown("#### ⏱️ 超时错误")
                                for i, err in enumerate(timeout_errors, 1):
                                    st.error(f"**{i}. {err['filename']}**")
                                    st.caption(f"错误信息: {err['error']}")
                            
                            if other_errors:
                                st.markdown("#### ❌ 其他错误")
                                for i, err in enumerate(other_errors, 1):
                                    st.error(f"**{i}. {err['filename']}**")
                                    st.caption(f"错误信息: {err['error']}")
                        else:
                            # 如果没有解析到错误列表，显示通用信息
                            if 'details' in fal_result:
                                st.json(fal_result['details'])
                            st.info("💡 提示：请查看下方实时处理日志获取详细错误信息")
                
                if success_count > 0:
                    model_names = {
                        'nano': 'Nano',
                        'nanopro': 'Nano Banana Pro',
                        'flux2': 'Flux 2',
                        'qwen': 'Qwen'
                    }
                    model_name = model_names.get(config['FAL'].get('MODEL', 'nano'), 'Nano')
                    st.success(f"✅ **Fal {model_name} 任务完成！** 成功处理 **{success_count}** 张图片。")
            
            # 显示实时日志
            with log_container:
                with st.expander("📋 实时处理日志", expanded=False):
                    with log_lock:
                        for msg in log_messages[-20:]:  # 只显示最近20条
                            if "✅" in msg:
                                st.success(msg)
                            elif "❌" in msg or "Failed" in msg or "失败" in msg:
                                st.error(msg)
                            elif "⏱️" in msg or "超时" in msg or "timeout" in msg.lower():
                                st.warning(msg)
                            else:
                                st.text(msg)
            
            config['MESHY']['INPUT_FOLDER'] = fal_result['output_dir']
            st.info(f"📁 Meshy 输入路径已自动设置为: {config['MESHY']['INPUT_FOLDER']}")
            
        except Exception as e:
            model_names = {
                'nano': 'Nano',
                'nanopro': 'Nano Banana Pro',
                'flux2': 'Flux 2',
                'qwen': 'Qwen'
            }
            model_name = model_names.get(config['FAL'].get('MODEL', 'nano'), 'Nano')
            with status_placeholder:
                st.error(f"❌ Fal {model_name} 任务失败: {e}")
            with error_container:
                st.error(f"任务执行出错: {str(e)}")
                st.exception(e)
            return
    
    # ----------------------------------------------------
    # 步骤 2: 3D 模型生成 (Meshy 或 Tripo)
    # ----------------------------------------------------
    if config['FLOW']['RUN_MESHY']:
        model_type = config['MESHY'].get('MODEL_TYPE', 'meshy')
        model_name = "Tripo" if model_type == 'tripo' else "Meshy"
        st.subheader(f"2. {model_name} 3D 模型生成 (via run_{model_type}_task.py)")
        try:
            if model_type == 'tripo':
                # 调用 Tripo API
                result = run_tripo_task(
                    api_key=config['MESHY']['API_KEY'],
                    input_folder=config['MESHY']['INPUT_FOLDER'],
                    output_folder=config['MESHY']['OUTPUT_DIR'],
                    mesh_resolution=config['MESHY'].get('MESH_RESOLUTION', 'standard'),
                    image_optimization=config['MESHY'].get('IMAGE_OPTIMIZATION', False)
                )
            else:
                # 调用 Meshy API
                result = run_meshy_single_task(
                    api_key=config['MESHY']['API_KEY'],
                    input_folder=config['MESHY']['INPUT_FOLDER'],
                    output_folder=config['MESHY']['OUTPUT_DIR'],
                    ai_model=config['MESHY']['AI_MODEL'],
                    enable_pbr=config['MESHY']['ENABLE_PBR'],
                    should_remesh=config['MESHY']['SHOULD_REMESH']
                )
            
            st.success(f"{model_name} 任务完成！成功: {result['success_count']} 个。")
            
            if result['failure_count'] > 0:
                st.warning(f"有 {result['failure_count']} 个任务失败。")
                
                # 如果有失败任务，显示重试按钮
                if 'failed_list' in result and result['failed_list']:
                    st.markdown("---")
                    st.markdown("### 🔄 重试失败的任务")
                    if st.button("🔄 立即重试失败的任务", type="primary", key="retry_3d_immediate"):
                        st.info("正在重试失败的任务...")
                        try:
                            if model_type == 'tripo':
                                retry_result = run_tripo_task(
                                    api_key=config['MESHY']['API_KEY'],
                                    input_folder="",  # 不使用，因为用 retry_list
                                    output_folder=config['MESHY']['OUTPUT_DIR'],
                                    mesh_resolution=config['MESHY'].get('MESH_RESOLUTION', 'standard'),
                                    image_optimization=config['MESHY'].get('IMAGE_OPTIMIZATION', False),
                                    retry_list=result['failed_list']
                                )
                            else:
                                retry_result = run_meshy_single_task(
                                    api_key=config['MESHY']['API_KEY'],
                                    input_folder="",  # 不使用，因为用 retry_list
                                    output_folder=config['MESHY']['OUTPUT_DIR'],
                                    ai_model=config['MESHY']['AI_MODEL'],
                                    enable_pbr=config['MESHY']['ENABLE_PBR'],
                                    should_remesh=config['MESHY']['SHOULD_REMESH'],
                                    retry_list=result['failed_list']
                                )
                            st.success(f"✅ 重试完成！成功: {retry_result['success_count']} 个，失败: {retry_result['failure_count']} 个。")
                            
                            if retry_result['failure_count'] == 0:
                                st.balloons()
                                st.info("🎉 所有任务都成功完成了！")
                            elif retry_result.get('failed_list'):
                                st.warning(f"仍有 {retry_result['failure_count']} 个任务失败，可以继续重试。")
                        except Exception as e:
                            st.error(f"重试失败: {e}")
                            st.exception(e)
            
            config['BLENDER']['INPUT_FOLDER'] = result['output_dir']
            st.info(f"Blender 输入路径已自动设置为: {config['BLENDER']['INPUT_FOLDER']}")
            
        except Exception as e:
            st.error(f"{model_name} 任务失败: {e}")
            return

    # ----------------------------------------------------
    # 步骤 3: Blender 批量导入与排列
    # ----------------------------------------------------
    if config['FLOW']['RUN_BLENDER']:
        st.subheader("3. Blender 批量导入与排列 (via run_blender_import_task.py)")
        
        # 1. 动态生成包含参数的启动脚本
        blender_script_filename = "scirpts/run_blender_import_task.py" # 引用实际文件名
        temp_launch_script = "temp_blender_launch.py"
        
        try:
            with open(temp_launch_script, 'w', encoding='utf-8') as f:
                # 关键：从 scirpts.run_blender_import_task 导入 run_blender_import_task 函数
                f.write("import sys\n")
                f.write("import os\n")
                f.write("# 添加项目根目录到 Python 路径\n")
                f.write(f"sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n")
                f.write("from scirpts.run_blender_import_task import run_blender_import_task\n")
                f.write(f"config = {{\n")
                f.write(f"    'folder_path': r'{config['BLENDER']['INPUT_FOLDER']}',\n")
                f.write(f"    'target_z_height': {config['BLENDER']['TARGET_Z_HEIGHT']},\n")
                f.write(f"    'min_spacing': {config['BLENDER']['MIN_SPACING']}\n")
                f.write(f"}}\n")
                f.write("run_blender_import_task(**config)\n")

            # 2. 构造 Blender 命令行调用
            blender_path = config['BLENDER'].get('BLENDER_EXE_PATH', 'blender')
            
            command = [
                blender_path,
                "-b", 
                "-P", temp_launch_script
            ]
            
            st.code(" ".join(command))
            st.info("正在执行 Blender 命令行。")

            result = subprocess.run(command, capture_output=True, text=True, check=True, cwd=os.getcwd())
            st.text("Blender Output:\n" + result.stdout)
            st.success("Blender 导入与排列任务完成！")
            
            os.remove(temp_launch_script) 
            
        except subprocess.CalledProcessError as e:
            st.error(f"Blender 任务执行失败: {e.stderr}")
            os.remove(temp_launch_script) if os.path.exists(temp_launch_script) else None
            return
        except FileNotFoundError:
             st.error(f"Blender 可执行文件未找到。")
             return
        except Exception as e:
             st.error(f"Blender 流程初始化失败: {e}")
             return

    # ----------------------------------------------------
    # 步骤 4: 飞书图片上传
    # ----------------------------------------------------
    if config['FLOW']['RUN_FEISHU']:
        st.subheader("4. 飞书图片上传 (via run_feishu_upload.py)")
        
        # 确定上传文件夹路径
        if config['FEISHU'].get('USE_MANUAL_FOLDER', False):
            # 使用手动输入的文件夹路径
            upload_folder = config['FEISHU'].get('IMAGE_FOLDER', '')
            if not upload_folder:
                st.error("请在上传配置中输入图片文件夹路径！")
                return
        else:
            # 自动模式：从工作流获取
            upload_folder = config['FAL']['OUTPUT_DIR'] if config['FLOW'].get('UPLOAD_FAL_OUTPUT', True) else config['GENERAL']['INPUT_FOLDER']
        
        feishu_config = {
            'APP_ID': config['FEISHU']['APP_ID'],
            'APP_SECRET': config['FEISHU']['APP_SECRET'],
            'IMAGE_FOLDER': upload_folder,
            'SPREADSHEET_TOKEN': config['FEISHU']['SHEET_TOKEN'],
            'SHEET_ID': config['FEISHU']['SHEET_ID'],
            'TARGET_COLUMN': config['FEISHU']['TARGET_COLUMN'],
            'TARGET_ROWS': config['FEISHU']['TARGET_ROWS'],
            'START_ROW': config['FEISHU']['START_ROW'],
            'COLUMN_WIDTH': config['FEISHU']['COL_WIDTH'],
            'ROW_HEIGHT': config['FEISHU']['ROW_HEIGHT']
        }
        
        try:
            # 调用 run_feishu_upload.py 中的 run_feishu_upload 函数
            feishu_result = run_feishu_upload(feishu_config)
            if feishu_result['success']:
                st.success(f"飞书上传任务完成！成功上传 {feishu_result['success_count']} 张图片。")
            else:
                st.warning(f"飞书上传任务失败: {feishu_result['message']}")
        except Exception as e:
            st.error(f"飞书上传任务失败: {e}")
            return
    
    st.balloons()
    st.header("🎉 工作流执行完毕！")


# =================================================================
# Streamlit UI 布局 (保持不变)
# =================================================================

def main_app():
    st.set_page_config(layout="wide", page_title="AI 资产自动化平台")
    st.title("💡 AI 资产自动化平台")
    
    # 使用 session_state 存储配置
    if 'config' not in st.session_state:
        st.session_state.config = {
            'GENERAL': {'INPUT_FOLDER': 'C:/temp/input'}, 
            'FLOW': {
                'RUN_FAL': True, 
                'RUN_MESHY': True, 
                'RUN_BLENDER': False,
                'RUN_FEISHU': False,
                'UPLOAD_FAL_OUTPUT': True
            },
            'FAL': {}, 'MESHY': {}, 'FEISHU': {}, 'BLENDER': {}
        }
    
    # ----------------------------------------------------
    # 侧边栏：参数配置
    # ----------------------------------------------------
    with st.sidebar:
        st.header("⚙️ 全局配置与流程控制")
        
        st.session_state.config['GENERAL']['INPUT_FOLDER'] = st.text_input(
            "💻 初始输入路径 (例如 Drive 同步目录):", 
            value=st.session_state.config['GENERAL'].get('INPUT_FOLDER', 'C:/temp/input')
        )
        
        st.subheader("流程启用/禁用")
        st.session_state.config['FLOW']['RUN_FAL'] = st.checkbox("✅ 1. Fal 图像编辑", value=True)
        st.session_state.config['FLOW']['RUN_MESHY'] = st.checkbox("✅ 2. 3D 模型生成", value=True)
        st.session_state.config['FLOW']['RUN_BLENDER'] = st.checkbox("✅ 3. Blender 批量导入", value=False)
        st.session_state.config['FLOW']['RUN_FEISHU'] = st.checkbox("✅ 4. 飞书上传", value=False)

        tabs = st.tabs(["Fal", "3D", "Blender", "飞书"])
        
        # --- Fal 配置 ---
        with tabs[0]:
            st.subheader("Fal 配置")
            
            # 使用可折叠区域组织配置，节省空间
            # 基础配置区域
            with st.expander("🔧 基础配置", expanded=True):
                # 模型选择下拉菜单
                model_options = ["nano", "nanopro", "flux2", "qwen"]
                model_labels = {"nano": "Nano Banana", "nanopro": "Nano Banana Pro", "flux2": "Flux 2", "qwen": "Qwen Image Edit"}
                current_model = st.session_state.config['FAL'].get('MODEL', 'nano')
                default_index = model_options.index(current_model) if current_model in model_options else 0
                
                fal_model = st.selectbox(
                    "选择 Fal 模型:",
                    options=model_options,
                    format_func=lambda x: model_labels[x],
                    index=default_index
                )
                st.session_state.config['FAL']['MODEL'] = fal_model
                
                st.session_state.config['FAL']['API_KEY'] = st.text_input("API Key:", value=st.session_state.config['FAL'].get('API_KEY', "efad19c5-8107-4a99-9368-9886231582ea:83ee0e742d71d0ccbbe7245160531a82"))
                st.session_state.config['FAL']['GDRIVE_ID'] = st.text_input("Drive 文件夹 ID:", value=st.session_state.config['FAL'].get('GDRIVE_ID', "1essA1_MC9PApdUqaW5f-am0-8HDVVlpf"))
                st.session_state.config['FAL']['GDRIVE_CRED_PATH'] = st.text_input("Drive Creds 路径:", value=st.session_state.config['FAL'].get('GDRIVE_CRED_PATH', r"D:\still-lamp-473103-e1-3eb7f88fd499.json"))
                st.session_state.config['FAL']['OUTPUT_DIR'] = st.text_input("输出目录 (Fal):", value=st.session_state.config['FAL'].get('OUTPUT_DIR', r"C:\temp\output\fal_images"))
            
            # 模型特有配置区域
            with st.expander(f"⚙️ {model_labels[fal_model]} 模型配置", expanded=True):
                # Nano 模型特有配置
                if fal_model == 'nano':
                    st.session_state.config['FAL']['NUM_INPUT_IMAGES'] = st.selectbox(
                        "输入图片数量 (每个任务):",
                        options=[1, 2, 3, 4, 5],
                        index=[1, 2, 3, 4, 5].index(st.session_state.config['FAL'].get('NUM_INPUT_IMAGES', 1)) if st.session_state.config['FAL'].get('NUM_INPUT_IMAGES', 1) in [1, 2, 3, 4, 5] else 0,
                        help="批量处理时，会按文件名前缀分组（如001_1.png, 001_2.png），每个前缀最多使用指定数量的图片作为输入"
                    )
                    aspect_options = ["auto", "16:9", "1:1", "9:16"]
                    current_aspect = st.session_state.config['FAL'].get('ASPECT_RATIO', "auto")
                    aspect_index = aspect_options.index(current_aspect) if current_aspect in aspect_options else 0
                    st.session_state.config['FAL']['ASPECT_RATIO'] = st.selectbox(
                        "输出比例:", 
                        options=aspect_options,
                        index=aspect_index
                    )
                elif fal_model == 'nanopro':
                    # Nano Banana Pro 特有配置
                    st.session_state.config['FAL']['NUM_INPUT_IMAGES'] = st.selectbox(
                        "输入图片数量 (每个任务):",
                        options=[1, 2, 3, 4, 5],
                        index=[1, 2, 3, 4, 5].index(st.session_state.config['FAL'].get('NUM_INPUT_IMAGES', 1)) if st.session_state.config['FAL'].get('NUM_INPUT_IMAGES', 1) in [1, 2, 3, 4, 5] else 0,
                        help="批量处理时，会按文件名前缀分组（如001_1.png, 001_2.png），每个前缀最多使用指定数量的图片作为输入"
                    )
                    aspect_options = ["auto", "21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16"]
                    current_aspect = st.session_state.config['FAL'].get('ASPECT_RATIO', "auto")
                    aspect_index = aspect_options.index(current_aspect) if current_aspect in aspect_options else 0
                    st.session_state.config['FAL']['ASPECT_RATIO'] = st.selectbox(
                        "输出比例:", 
                        options=aspect_options,
                        index=aspect_index
                    )
                    st.session_state.config['FAL']['NUM_IMAGES'] = st.number_input(
                        "生成图片数量 (每个任务):",
                        min_value=1,
                        max_value=10,
                        value=st.session_state.config['FAL'].get('NUM_IMAGES', 1),
                        help="每个任务生成的图片数量"
                    )
                    st.session_state.config['FAL']['RESOLUTION'] = st.selectbox(
                        "分辨率:",
                        options=["1K", "2K", "4K"],
                        index=["1K", "2K", "4K"].index(st.session_state.config['FAL'].get('RESOLUTION', "1K")) if st.session_state.config['FAL'].get('RESOLUTION', "1K") in ["1K", "2K", "4K"] else 0
                    )
                    st.session_state.config['FAL']['OUTPUT_FORMAT'] = st.selectbox(
                        "输出格式:",
                        options=["png", "jpeg", "webp"],
                        index=["png", "jpeg", "webp"].index(st.session_state.config['FAL'].get('OUTPUT_FORMAT', "png")) if st.session_state.config['FAL'].get('OUTPUT_FORMAT', "png") in ["png", "jpeg", "webp"] else 0
                    )
                elif fal_model == 'qwen':
                    # Qwen 模型特有配置
                    st.session_state.config['FAL']['NEGATIVE_PROMPT'] = st.text_area(
                        "负面提示词 (Negative Prompt):",
                        value=st.session_state.config['FAL'].get('NEGATIVE_PROMPT', "realism")
                    )
                    st.session_state.config['FAL']['STRENGTH'] = st.slider(
                        "编辑强度 (Strength):",
                        min_value=0.0,
                        max_value=1.0,
                        value=float(st.session_state.config['FAL'].get('STRENGTH', 0.94)),
                        step=0.01,
                        help="控制编辑的强度，值越大编辑效果越明显"
                    )
                    st.session_state.config['FAL']['GUIDANCE_SCALE'] = st.number_input(
                        "引导强度 (Guidance Scale):",
                        min_value=0.0,
                        max_value=20.0,
                        value=float(st.session_state.config['FAL'].get('GUIDANCE_SCALE', 4.0)),
                        step=0.1
                    )
                    st.session_state.config['FAL']['NUM_INFERENCE_STEPS'] = st.number_input(
                        "推理步数 (Num Inference Steps):",
                        min_value=1,
                        max_value=100,
                        value=st.session_state.config['FAL'].get('NUM_INFERENCE_STEPS', 30)
                    )
                    col1, col2 = st.columns(2)
                    with col1:
                        st.session_state.config['FAL']['IMAGE_WIDTH'] = st.number_input(
                            "图片宽度 (Width):",
                            min_value=256,
                            max_value=2048,
                            value=st.session_state.config['FAL'].get('IMAGE_WIDTH', 768),
                            step=64
                        )
                    with col2:
                        st.session_state.config['FAL']['IMAGE_HEIGHT'] = st.number_input(
                            "图片高度 (Height):",
                            min_value=256,
                            max_value=2048,
                            value=st.session_state.config['FAL'].get('IMAGE_HEIGHT', 1024),
                            step=64
                        )
                    st.session_state.config['FAL']['OUTPUT_FORMAT'] = st.selectbox(
                        "输出格式:",
                        options=["png", "jpeg", "webp"],
                        index=["png", "jpeg", "webp"].index(st.session_state.config['FAL'].get('OUTPUT_FORMAT', "png")) if st.session_state.config['FAL'].get('OUTPUT_FORMAT', "png") in ["png", "jpeg", "webp"] else 0
                    )
                else:
                    # Flux 2 模型特有配置
                    st.session_state.config['FAL']['NUM_INFERENCE_STEPS'] = st.number_input(
                        "推理步数 (Num Inference Steps):", 
                        min_value=1, 
                        max_value=100, 
                        value=st.session_state.config['FAL'].get('NUM_INFERENCE_STEPS', 28)
                    )
                    st.session_state.config['FAL']['GUIDANCE_SCALE'] = st.number_input(
                        "引导强度 (Guidance Scale):", 
                        min_value=0.0, 
                        max_value=20.0, 
                        value=float(st.session_state.config['FAL'].get('GUIDANCE_SCALE', 2.5)),
                        step=0.1
                    )
            
            # Prompt 配置区域
            with st.expander("📝 Prompt 配置", expanded=True):
                st.session_state.config['FAL']['PROMPT'] = st.text_area(
                    "编辑 Prompt:", 
                    value=st.session_state.config['FAL'].get('PROMPT', "A highly detailed, fully textured 3D render..."),
                    height=100
                )

        # --- Meshy/Tripo 配置 ---
        with tabs[1]:
            st.subheader("3D 模型生成配置")
            
            # 模型类型选择
            model_type_options = ["meshy", "tripo"]
            model_type_labels = {"meshy": "Meshy", "tripo": "Tripo"}
            current_model_type = st.session_state.config['MESHY'].get('MODEL_TYPE', 'meshy')
            model_type_index = model_type_options.index(current_model_type) if current_model_type in model_type_options else 0
            
            st.session_state.config['MESHY']['MODEL_TYPE'] = st.selectbox(
                "选择 3D 生成模型:",
                options=model_type_options,
                format_func=lambda x: model_type_labels[x],
                index=model_type_index
            )
            
            model_type = st.session_state.config['MESHY']['MODEL_TYPE']
            
            # 根据模型类型设置默认 API Key
            if model_type == 'tripo':
                default_api_key = st.session_state.config['MESHY'].get('API_KEY', "tcli_3306fccfd9d64043b2c744aa3380c80d")
            else:
                default_api_key = st.session_state.config['MESHY'].get('API_KEY', "YOUR_MESHY_KEY")
            
            st.session_state.config['MESHY']['API_KEY'] = st.text_input(
                f"API Key ({model_type_labels[model_type]}):", 
                value=default_api_key
            )
            st.session_state.config['MESHY']['INPUT_FOLDER'] = st.text_input(
                "输入目录:", 
                value=st.session_state.config['MESHY'].get('INPUT_FOLDER', r"C:\temp\output\fal_images"), 
                disabled=st.session_state.config['FLOW']['RUN_FAL']
            )
            st.session_state.config['MESHY']['OUTPUT_DIR'] = st.text_input(
                "输出目录 (GLB):", 
                value=st.session_state.config['MESHY'].get('OUTPUT_DIR', r"C:\temp\output\meshy_glb")
            )
            
            if model_type == 'meshy':
                # Meshy 特有配置
                ai_model_options = ["latest", "meshy-5", "meshy-4"]
                current_model = st.session_state.config['MESHY'].get('AI_MODEL', 'latest')
                model_index = ai_model_options.index(current_model) if current_model in ai_model_options else 0
                st.session_state.config['MESHY']['AI_MODEL'] = st.selectbox(
                    "AI 模型:", 
                    options=ai_model_options, 
                    index=model_index,
                    help="latest: 最新模型; meshy-5: Meshy 5 模型; meshy-4: Meshy 4 模型"
                )
                st.session_state.config['MESHY']['ENABLE_PBR'] = st.checkbox("启用 PBR", value=st.session_state.config['MESHY'].get('ENABLE_PBR', True))
                st.session_state.config['MESHY']['SHOULD_REMESH'] = st.checkbox("启用 Remesh", value=st.session_state.config['MESHY'].get('SHOULD_REMESH', False))
            else:
                # Tripo 特有配置
                mesh_resolution_options = ["standard", "ultra"]
                current_resolution = st.session_state.config['MESHY'].get('MESH_RESOLUTION', 'standard')
                resolution_index = mesh_resolution_options.index(current_resolution) if current_resolution in mesh_resolution_options else 0
                st.session_state.config['MESHY']['MESH_RESOLUTION'] = st.selectbox(
                    "网格分辨率 (Mesh Resolution):",
                    options=mesh_resolution_options,
                    index=resolution_index,
                    help="standard: 标准分辨率; ultra: 超高分辨率"
                )
                st.session_state.config['MESHY']['IMAGE_OPTIMIZATION'] = st.checkbox(
                    "启用图像优化 (Image Optimization)", 
                    value=st.session_state.config['MESHY'].get('IMAGE_OPTIMIZATION', False),
                    help="启用图像优化可以提高生成质量，但可能需要更长的处理时间"
                )
            
        # --- Blender 配置 ---
        with tabs[2]:
            st.subheader("Blender 配置")
            st.session_state.config['BLENDER']['BLENDER_EXE_PATH'] = st.text_input("Blender Exe 路径:", value="blender", help="如果不在环境变量中，请填写完整路径。")
            st.session_state.config['BLENDER']['INPUT_FOLDER'] = st.text_input("GLB 输入目录 (Blender):", value=r"C:\temp\output\meshy_glb", disabled=st.session_state.config['FLOW']['RUN_MESHY'])
            st.session_state.config['BLENDER']['TARGET_Z_HEIGHT'] = st.number_input("目标高度 (Z轴, m):", value=1.0, min_value=0.1)
            st.session_state.config['BLENDER']['MIN_SPACING'] = st.number_input("最小间距 (X轴, m):", value=1.5, min_value=0.1)

        # --- 飞书配置 ---
        with tabs[3]:
            st.subheader("飞书配置")
            st.session_state.config['FEISHU']['APP_ID'] = st.text_input("App ID:", value=st.session_state.config['FEISHU'].get('APP_ID', "cli_a85f408da38c900e"))
            st.session_state.config['FEISHU']['APP_SECRET'] = st.text_input("App Secret:", value=st.session_state.config['FEISHU'].get('APP_SECRET', "iGCgY8vsPwFRubo6xLH8qgQwjD717LvA"))
            st.session_state.config['FEISHU']['SHEET_TOKEN'] = st.text_input("Spreadsheet Token:", value=st.session_state.config['FEISHU'].get('SHEET_TOKEN', "VebEsJkvDhtBbMtELTdcaM0anpc"))
            st.session_state.config['FEISHU']['SHEET_ID'] = st.text_input("工作表 ID:", value=st.session_state.config['FEISHU'].get('SHEET_ID', "8bc912"))
            st.session_state.config['FEISHU']['TARGET_COLUMN'] = st.text_input("目标列字母 (e.g., A):", value=st.session_state.config['FEISHU'].get('TARGET_COLUMN', "A"))
            st.session_state.config['FEISHU']['START_ROW'] = st.number_input("起始行号 (e.g., 3):", value=st.session_state.config['FEISHU'].get('START_ROW', 1), min_value=1)
            st.session_state.config['FEISHU']['TARGET_ROWS'] = st.number_input("最大上传行数:", value=st.session_state.config['FEISHU'].get('TARGET_ROWS', 100), min_value=1)
            st.session_state.config['FEISHU']['COL_WIDTH'] = st.number_input("列宽 (px):", value=st.session_state.config['FEISHU'].get('COL_WIDTH', 250), min_value=50)
            st.session_state.config['FEISHU']['ROW_HEIGHT'] = st.number_input("行高 (px):", value=st.session_state.config['FEISHU'].get('ROW_HEIGHT', 180), min_value=50)
            
            st.markdown("---")
            st.markdown("### 📁 图片文件夹路径配置")
            
            # 文件夹路径输入方式选择
            folder_input_mode = st.radio(
                "选择文件夹输入方式:",
                options=["自动（从工作流）", "手动输入"],
                index=0 if not st.session_state.config['FEISHU'].get('USE_MANUAL_FOLDER', False) else 1
            )
            st.session_state.config['FEISHU']['USE_MANUAL_FOLDER'] = (folder_input_mode == "手动输入")
            
            if st.session_state.config['FEISHU']['USE_MANUAL_FOLDER']:
                # 手动输入模式
                st.session_state.config['FEISHU']['IMAGE_FOLDER'] = st.text_area(
                    "图片文件夹路径 (支持多个路径，用分号、逗号或换行分隔):",
                    value=st.session_state.config['FEISHU'].get('IMAGE_FOLDER', ""),
                    height=100,
                    help="可以输入多个文件夹路径，用分号(;)、逗号(,)或换行分隔。例如：\nC:\\folder1\nC:\\folder2\n或：C:\\folder1;C:\\folder2"
                )
            else:
                # 自动模式（从工作流）
                st.session_state.config['FLOW']['UPLOAD_FAL_OUTPUT'] = st.checkbox(
                    "上传 Fal 输出的图片 (否则上传 Meshy 输入图片)", 
                    value=st.session_state.config['FLOW'].get('UPLOAD_FAL_OUTPUT', True),
                    disabled=not st.session_state.config['FLOW']['RUN_FAL']
                )
        

    # ----------------------------------------------------
    # 主区域：执行按钮
    # ----------------------------------------------------
    st.markdown("---")
    
    # 流程执行按钮
    col1, col2 = st.columns([1, 1])
    with col1:
        if st.button("🚀 启动自动化工作流", type="primary", use_container_width=True):
            run_full_workflow(st.session_state.config)
    
    with col2:
        pass
    
    st.markdown("---")
    
    # 3D 模型失败任务重试功能
    st.subheader("🔄 3D 模型失败任务重试")
    
    # 检查是否有失败任务文件（支持 Meshy 和 Tripo）
    output_dir = st.session_state.config['MESHY'].get('OUTPUT_DIR', r"C:\temp\output\meshy_glb")
    model_type = st.session_state.config['MESHY'].get('MODEL_TYPE', 'meshy')
    
    # 根据模型类型确定失败任务文件名
    if model_type == 'tripo':
        failed_file_path = os.path.join(output_dir, "tripo_failed_tasks_single.json")
        model_name = "Tripo"
    else:
        failed_file_path = os.path.join(output_dir, "meshy_failed_tasks_single.json")
        model_name = "Meshy"
    
    # 如果当前模型类型的文件不存在，尝试查找另一个
    if not os.path.exists(failed_file_path):
        alt_file = os.path.join(output_dir, "tripo_failed_tasks_single.json" if model_type == 'meshy' else "meshy_failed_tasks_single.json")
        if os.path.exists(alt_file):
            failed_file_path = alt_file
            model_name = "Tripo" if model_type == 'meshy' else "Meshy"
    
    if os.path.exists(failed_file_path):
        try:
            with open(failed_file_path, 'r', encoding='utf-8') as f:
                failed_list = json.load(f)
            
            if failed_list and len(failed_list) > 0:
                st.warning(f"📋 检测到 {len(failed_list)} 个失败的 {model_name} 任务")
                st.info(f"失败任务文件位置: `{failed_file_path}`")
                
                col1, col2 = st.columns(2)
                with col1:
                    if st.button("🔄 重试所有失败的任务", type="primary", key="retry_all_failed_3d"):
                        st.info("正在重试失败的任务...")
                        try:
                            # 根据失败文件类型确定使用哪个 API
                            use_tripo = "tripo" in failed_file_path
                            
                            if use_tripo:
                                retry_result = run_tripo_task(
                                    api_key=st.session_state.config['MESHY']['API_KEY'],
                                    input_folder="",  # 不使用，因为用 retry_list
                                    output_folder=st.session_state.config['MESHY']['OUTPUT_DIR'],
                                    mesh_resolution=st.session_state.config['MESHY'].get('MESH_RESOLUTION', 'standard'),
                                    image_optimization=st.session_state.config['MESHY'].get('IMAGE_OPTIMIZATION', False),
                                    retry_list=failed_list
                                )
                            else:
                                retry_result = run_meshy_single_task(
                                    api_key=st.session_state.config['MESHY']['API_KEY'],
                                    input_folder="",  # 不使用，因为用 retry_list
                                    output_folder=st.session_state.config['MESHY']['OUTPUT_DIR'],
                                    ai_model=st.session_state.config['MESHY'].get('AI_MODEL', 'latest'),
                                    enable_pbr=st.session_state.config['MESHY'].get('ENABLE_PBR', True),
                                    should_remesh=st.session_state.config['MESHY'].get('SHOULD_REMESH', False),
                                    retry_list=failed_list
                                )
                            st.success(f"✅ 重试完成！成功: {retry_result['success_count']} 个，失败: {retry_result['failure_count']} 个。")
                            
                            if retry_result['failure_count'] == 0:
                                st.balloons()
                                st.info("🎉 所有任务都成功完成了！")
                            elif retry_result.get('failed_list'):
                                st.warning(f"仍有 {retry_result['failure_count']} 个任务失败，可以继续重试。")
                                # 自动刷新以更新失败任务列表
                                st.rerun()
                        except Exception as e:
                            st.error(f"重试失败: {e}")
                            st.exception(e)
                
                with col2:
                    if st.button("📋 查看失败任务列表", key="view_failed_3d_list"):
                        with st.expander("失败任务列表", expanded=True):
                            for i, failed_path in enumerate(failed_list, 1):
                                st.text(f"{i}. {os.path.basename(failed_path)}")
                                st.caption(f"   {failed_path}")
            else:
                st.success("✅ 没有失败的任务需要重试")
        except Exception as e:
            st.error(f"读取失败任务文件出错: {e}")
            st.exception(e)
    else:
        st.info("ℹ️ 未找到失败任务文件。如果之前有任务失败，失败任务文件会保存在输出目录中。")
        st.caption(f"预期文件位置: `{failed_file_path}`")
    
    st.markdown("---")
        
    # 显示配置的辅助按钮
    if st.button("显示当前配置 (用于调试)"):
        st.json(st.session_state.config)
        
    st.markdown("---")
    
    st.markdown("---")
    st.info("工作流执行信息将显示在此处。")

if __name__ == "__main__":
    main_app()