import requests
import time
import os
import base64
import re
import json
from pathlib import Path
from typing import List, Dict, Any, Union
from collections import defaultdict
from tqdm import tqdm # 引入 tqdm 方便在命令行或 Streamlit 中显示进度

# API 配置 - 基础 URL 不变，密钥和路径将作为参数传入
BASE_URL = "https://api.meshy.ai/openapi/v1"
SUPPORTED_FORMATS = {'.jpg', '.jpeg', '.png'}

# =================================================================
# 【工具函数 - 保持原逻辑不变】
# =================================================================

def image_to_data_uri(image_path: str) -> str:
    """将图片文件转换为 base64 data URI"""
    # ... (保持原逻辑)
    with open(image_path, 'rb') as image_file:
        image_data = image_file.read()
        base64_data = base64.b64encode(image_data).decode('utf-8')
        
        ext = Path(image_path).suffix.lower()
        if ext == '.png':
            mime_type = 'image/png'
        elif ext in ['.jpg', '.jpeg']:
            mime_type = 'image/jpeg'
        else:
            mime_type = 'image/jpeg'
        
        return f"data:{mime_type};base64,{base64_data}"


def get_image_files(folder_path: str) -> List[str]:
    """获取文件夹中所有支持的图片文件"""
    folder = Path(folder_path)
    image_files = []
    
    if not folder.exists():
        print(f"❌ 警告: 输入文件夹不存在: {folder_path}")
        return []
        
    for file_path in folder.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in SUPPORTED_FORMATS:
            image_files.append(str(file_path))
    
    return sorted(image_files)

# group_multiview_images 逻辑在此单图转3D脚本中不需要，但保留以防流程需要。
# 在 run_meshy_single_task 中，我们直接使用 get_image_files 的结果。


def download_file(url: str, save_path: str):
    """下载文件"""
    response = requests.get(url, stream=True)
    response.raise_for_status() 
    
    with open(save_path, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    return True

# =================================================================
# 【核心 API 交互函数 - 接收 API KEY 和任务参数】
# =================================================================

def create_image_to_3d_task(
    image_path: str, 
    api_key: str,
    ai_model: str = "latest",
    should_texture: bool = True,
    enable_pbr: bool = True,
    should_remesh: bool = False
) -> str:
    """创建 Image to 3D 任务（单图输入），所有配置作为参数传入"""
    
    headers = {
        "Authorization": f"Bearer {api_key}", # 使用传入的 API KEY
        "Content-Type": "application/json"
    }
    
    image_data_uri = image_to_data_uri(image_path)
    
    payload = {
        "image_url": image_data_uri,
        "ai_model": ai_model,
        "should_texture": should_texture,
        "enable_pbr": enable_pbr,
        "should_remesh": should_remesh,
    }
    
    try:
        response = requests.post(
            f"{BASE_URL}/image-to-3d",
            headers=headers,
            json=payload,
            timeout=30
        )
        
        if response.status_code in [200, 202]:
            response_data = response.json()
            task_id = response_data.get("result")
            if not task_id:
                raise Exception(f"响应中未找到 task_id: {response_data}")
            return task_id
        else:
            error_msg = response.text
            try:
                error_json = response.json()
                error_msg = error_json.get("message", error_msg)
            except:
                pass
            raise Exception(f"创建任务失败: {response.status_code} - {error_msg}")
    except requests.exceptions.RequestException as e:
        raise Exception(f"网络请求失败或超时: {str(e)}")


def get_task_status(task_id: str, api_key: str) -> Dict:
    """获取任务状态，接收 API KEY"""
    headers = {
        "Authorization": f"Bearer {api_key}" # 使用传入的 API KEY
    }
    
    try:
        response = requests.get(
            f"{BASE_URL}/image-to-3d/{task_id}",
            headers=headers,
            timeout=30
        )
        
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        raise Exception(f"查询任务失败: {str(e)}")

# =================================================================
# 【核心逻辑函数】
# =================================================================

def process_meshy_tasks(
    task_mapping: Dict[str, str], 
    api_key: str, 
    output_folder: str, 
    wait_time_seconds: int
) -> Dict[str, Any]:
    """
    轮询 Meshy 任务状态并下载结果。
    
    参数:
        task_mapping: {task_id: image_path}
        api_key: Meshy API Key
        output_folder: GLB 模型输出文件夹路径。
        wait_time_seconds: 轮询等待时间 (秒)。
        
    返回:
        包含结果和失败任务列表的字典。
    """
    completed_tasks = set()
    failed_tasks = set()
    
    task_ids_to_process = list(task_mapping.keys())
    
    with tqdm(total=len(task_ids_to_process), desc="Waiting for 3D Generation") as pbar:
        while len(completed_tasks) + len(failed_tasks) < len(task_mapping):
            pending_tasks = list(set(task_mapping.keys()) - completed_tasks - failed_tasks)
            
            # 轮询所有待处理任务
            for task_id in pending_tasks:
                image_path = task_mapping[task_id]
                image_name = Path(image_path).stem
                
                try:
                    task_data = get_task_status(task_id, api_key)
                    status = task_data.get("status")
                    progress = task_data.get("progress", 0)
                    
                    pbar.set_postfix({"File": image_name, "Status": status, "Progress": f"{progress}%"})
                    
                    if status == "SUCCEEDED":
                        glb_url = task_data.get("model_urls", {}).get("glb")
                        if glb_url:
                            output_filename = f"{image_name}.glb"
                            output_path = os.path.join(output_folder, output_filename)
                            
                            download_file(glb_url, output_path)
                            print(f"\n  ✓ 下载完成: {output_filename}")
                            completed_tasks.add(task_id)
                            pbar.update(1)
                        else:
                            print(f"\n  ✗ {image_name}: 未找到 GLB 下载链接")
                            failed_tasks.add(task_id)
                            pbar.update(1)
                    
                    elif status == "FAILED":
                        error_msg = task_data.get('task_error', {}).get('message', '未知错误')
                        print(f"\n  ✗ {image_name} 任务失败: {error_msg}")
                        failed_tasks.add(task_id)
                        pbar.update(1)
                    
                    # PENDING 或 IN_PROGRESS，跳过
                
                except Exception as e:
                    print(f"\n  ✗ {image_name} 查询任务失败: {e}")
            
            if len(completed_tasks) + len(failed_tasks) < len(task_mapping):
                time.sleep(wait_time_seconds)
    
    # 返回结果
    return {
        "completed_tasks": completed_tasks,
        "failed_tasks": failed_tasks
    }


def submit_meshy_tasks(
    image_paths: List[str], 
    api_key: str, 
    ai_model: str, 
    should_texture: bool, 
    enable_pbr: bool, 
    should_remesh: bool
) -> Dict[str, str]:
    """
    提交任务并返回 {task_id: image_path} 映射。
    """
    task_mapping = {}  # {task_id: image_path}
    
    for image_path in tqdm(image_paths, desc="Submitting Meshy Tasks"):
        image_name = Path(image_path).name
        
        try:
            task_id = create_image_to_3d_task(
                image_path, api_key, ai_model, should_texture, enable_pbr, should_remesh
            )
            task_mapping[task_id] = image_path
            # print(f"  ✓ 任务创建成功，ID: {task_id}")
        except Exception as e:
            print(f"  ✗ {image_name} 任务创建失败: {e}")
            continue
        
        time.sleep(1) # API 限流保护
        
    return task_mapping


# =================================================================
# 【主执行函数 - Streamlit 接口】
# =================================================================

def run_meshy_single_task(
    api_key: str, 
    input_folder: str, 
    output_folder: str,
    ai_model: str = "latest",
    enable_pbr: bool = True,
    should_remesh: bool = False,
    should_texture: bool = True,
    wait_time_seconds: int = 30,
    retry_list: Union[List[str], None] = None # 新增参数：用于接收重试的图片列表
) -> Dict[str, Any]:
    """
    执行 Meshy Single-Image to 3D 批量任务的主入口函数。
    
    参数:
        api_key: Meshy API 密钥。
        input_folder: 输入图片文件夹路径。
        output_folder: GLB 模型输出文件夹路径。
        ... (其他配置参数)
        retry_list: 可选，如果提供，则只处理该列表中的图片路径（用于重试）。
        
    返回:
        包含成功和失败任务信息的字典。
    """
    
    print(f"\n--- 🚀 开始 Meshy 单图转 3D 任务 ---")
    os.makedirs(output_folder, exist_ok=True)
    
    # 1. 获取图片文件列表
    if retry_list is not None:
        image_files = sorted(retry_list)
        print(f"正在重试 {len(image_files)} 个失败的任务...")
    else:
        image_files = get_image_files(input_folder)
        print(f"找到 {len(image_files)} 个图片文件...")

    if not image_files:
        print("未找到图片文件，退出。")
        return {"success_count": 0, "failure_count": 0}
        
    # 2. 批量提交任务
    task_mapping = submit_meshy_tasks(
        image_files, api_key, ai_model, should_texture, enable_pbr, should_remesh
    )
    
    if not task_mapping:
        print("没有成功创建任何任务，退出。")
        return {"success_count": 0, "failure_count": 0}
    
    print(f"\n成功创建 {len(task_mapping)} 个任务。开始等待和轮询...")
    
    # 3. 轮询任务状态并下载
    results = process_meshy_tasks(task_mapping, api_key, output_folder, wait_time_seconds)
    completed_tasks = results["completed_tasks"]
    failed_tasks = results["failed_tasks"]
    
    # 4. 总结和失败任务保存
    success_count = len(completed_tasks)
    failure_count = len(failed_tasks)
    print("\n=== Meshy 任务完成总结 ===")
    print(f"成功: {success_count} 个")
    print(f"失败: {failure_count} 个")
    
    # 整理失败任务信息 (返回给 Streamlit，同时可以保存到文件)
    failed_image_paths = []
    for task_id in failed_tasks:
        if task_id in task_mapping:
            failed_image_paths.append(task_mapping[task_id])
    
    if failed_image_paths:
        failed_file = os.path.join(output_folder, "meshy_failed_tasks_single.json")
        with open(failed_file, 'w', encoding='utf-8') as f:
            json.dump(failed_image_paths, f, ensure_ascii=False, indent=2)
        print(f"\n失败任务信息已保存到: {failed_file}")
    
    return {
        "success_count": success_count,
        "failure_count": failure_count,
        "output_dir": output_folder,
        "failed_list": failed_image_paths # 返回失败列表，供 Streamlit 界面驱动重试
    }


# =================================================================
# 【重试机制改造】
# =================================================================
# 平台化后，我们不再需要 __main__ 中的命令行重试入口，
# 而是由 Streamlit 界面读取 failed_list 并再次调用 run_meshy_single_task(retry_list=...)

# 以下函数用于兼容旧脚本或在 Streamlit 流程中作为独立重试调用：
def retry_meshy_tasks(output_folder: str, api_key: str, **kwargs):
    """
    （替代原 retry_failed_tasks）
    从失败文件中读取列表并调用 run_meshy_single_task 进行重试。
    """
    failed_file = os.path.join(output_folder, "meshy_failed_tasks_single.json")
    
    if not os.path.exists(failed_file):
        print(f"未找到失败任务文件: {failed_file}")
        return
    
    with open(failed_file, 'r', encoding='utf-8') as f:
        failed_images = json.load(f)
    
    if not failed_images:
        print("没有失败的任务需要重试")
        return

    # 重新运行失败列表
    # 传入 **kwargs 确保所有配置（如 ai_model, enable_pbr 等）都被传递
    run_meshy_single_task(
        api_key=api_key, 
        input_folder="", # 不使用 input_folder 参数，因为我们使用 retry_list
        output_folder=output_folder, 
        retry_list=failed_images,
        **kwargs # 传入所有其他参数
    )


if __name__ == "__main__":
    # ⚠️ 示例：这里需要配置您的实际参数
    # 如果您需要在命令行测试重试，需要先运行一次 run_meshy_single_task 生成失败文件
    # ----------------------------------------------------
    TEST_CONFIG = {
        "api_key": "YOUR_MESHY_API_KEY_HERE", 
        "input_folder": r"Z:\liqi\multiview首图数据集", 
        "output_folder": r"Z:\Meshy6_preview_multiview_eval\PK_models\multiview_20251204_meshy5首图_glb",
        "ai_model": "latest",
        "enable_pbr": True,
        "should_remesh": False,
        "wait_time_seconds": 20, 
    }
    
    # if len(sys.argv) > 1 and sys.argv[1] == "retry":
    #     retry_meshy_tasks(**TEST_CONFIG) # 命令行重试
    # else:
    #     run_meshy_single_task(**TEST_CONFIG) # 正常运行
    print("请配置 TEST_CONFIG 并取消注释 run_meshy_single_task 即可测试。")