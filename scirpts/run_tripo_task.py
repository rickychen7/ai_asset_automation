import requests
import time
import os
import base64
import json
from pathlib import Path
from typing import List, Dict, Any, Union
from tqdm import tqdm

# API 配置
BASE_URL = "https://api.tripo3d.ai/v1"
SUPPORTED_FORMATS = {'.jpg', '.jpeg', '.png'}

# =================================================================
# 【工具函数】
# =================================================================

def image_to_data_uri(image_path: str) -> str:
    """
    将图片文件转换为 base64 data URI
    如果图片过大（>5MB），会给出警告
    """
    file_size = os.path.getsize(image_path)
    file_size_mb = file_size / (1024 * 1024)
    
    # 检查文件大小并给出警告
    if file_size_mb > 5:
        print(f"  ⚠️ 警告: 图片文件较大 ({file_size_mb:.2f}MB)，base64编码后约为 {file_size_mb * 1.33:.2f}MB，可能导致连接问题")
    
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


def download_file(url: str, save_path: str):
    """下载文件"""
    response = requests.get(url, stream=True)
    response.raise_for_status() 
    
    with open(save_path, 'wb') as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    return True

# =================================================================
# 【核心 API 交互函数】
# =================================================================

def create_image_to_3d_task(
    image_path: str, 
    api_key: str,
    mesh_resolution: str = "standard",
    image_optimization: bool = False,
    max_retries: int = 3,
    retry_delay: float = 2.0
) -> str:
    """
    创建 Tripo Image to 3D 任务（单图输入），带重试机制
    
    参数:
        image_path: 图片文件路径
        api_key: Tripo API 密钥
        mesh_resolution: 网格分辨率 ("ultra" 或 "standard")
        image_optimization: 是否启用图像优化
        max_retries: 最大重试次数
        retry_delay: 重试延迟（秒），使用指数退避
    """
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    # 先获取文件大小，用于调整超时时间
    file_size_mb = os.path.getsize(image_path) / (1024 * 1024)
    base64_size_mb = file_size_mb * 1.33  # base64编码后大约增加33%
    
    # 将图片转换为 data URI
    image_data_uri = image_to_data_uri(image_path)
    
    payload = {
        "image": image_data_uri,
        "mesh_resolution": mesh_resolution,  # "ultra" 或 "standard"
        "image_optimization": image_optimization  # 图像优化开关
    }
    
    last_exception = None
    for attempt in range(max_retries):
        try:
            # 根据图片大小动态调整超时时间
            if base64_size_mb > 10:
                timeout = 300  # 超大图片使用5分钟超时
            elif base64_size_mb > 5:
                timeout = 240  # 大图片使用4分钟超时
            else:
                timeout = 180 if attempt == 0 else 240  # 正常图片首次180秒，重试时240秒
            
            # 添加连接池和重试配置
            session = requests.Session()
            adapter = requests.adapters.HTTPAdapter(
                max_retries=0,  # 我们手动处理重试
                pool_connections=1,
                pool_maxsize=1
            )
            session.mount('http://', adapter)
            session.mount('https://', adapter)
            
            print(f"  -> 正在上传图片 (原始大小 {file_size_mb:.2f}MB, base64编码后约 {base64_size_mb:.2f}MB, 超时 {timeout}秒)...")
            
            response = session.post(
                f"{BASE_URL}/generations",
                headers=headers,
                json=payload,
                timeout=timeout,
                stream=False  # 不使用流式传输
            )
            
            if response.status_code in [200, 201, 202]:
                response_data = response.json()
                task_id = response_data.get("id") or response_data.get("task_id") or response_data.get("generation_id")
                if not task_id:
                    raise Exception(f"响应中未找到 task_id: {response_data}")
                return task_id
            else:
                error_msg = response.text
                try:
                    error_json = response.json()
                    error_msg = error_json.get("message", error_json.get("error", error_msg))
                except:
                    pass
                raise Exception(f"创建任务失败: {response.status_code} - {error_msg}")
        
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, ConnectionResetError) as e:
            last_exception = e
            if attempt < max_retries - 1:
                # 指数退避：延迟时间 = retry_delay * (2 ^ attempt)
                delay = retry_delay * (2 ** attempt)
                print(f"  ⚠️ 连接错误，{delay:.1f}秒后重试 (尝试 {attempt + 1}/{max_retries})...")
                time.sleep(delay)
            else:
                raise Exception(f"网络请求失败（已重试 {max_retries} 次）: {str(e)}")
        
        except requests.exceptions.RequestException as e:
            # 其他请求错误不重试
            raise Exception(f"网络请求失败: {str(e)}")
    
    # 如果所有重试都失败
    raise Exception(f"网络请求失败（已重试 {max_retries} 次）: {str(last_exception)}")


def get_task_status(task_id: str, api_key: str) -> Dict:
    """获取任务状态"""
    headers = {
        "Authorization": f"Bearer {api_key}"
    }
    
    try:
        response = requests.get(
            f"{BASE_URL}/generations/{task_id}",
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

def process_tripo_tasks(
    task_mapping: Dict[str, str], 
    api_key: str, 
    output_folder: str, 
    wait_time_seconds: int
) -> Dict[str, Any]:
    """
    轮询 Tripo 任务状态并下载结果。
    
    参数:
        task_mapping: {task_id: image_path}
        api_key: Tripo API Key
        output_folder: GLB 模型输出文件夹路径
        wait_time_seconds: 轮询等待时间 (秒)
        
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
                    status = task_data.get("status") or task_data.get("state")
                    progress = task_data.get("progress", 0)
                    
                    pbar.set_postfix({"File": image_name, "Status": status, "Progress": f"{progress}%"})
                    
                    if status in ["completed", "succeeded", "SUCCEEDED"]:
                        # 获取下载链接（根据 Tripo API 响应结构）
                        glb_url = None
                        if "model_url" in task_data:
                            glb_url = task_data["model_url"]
                        elif "model" in task_data and isinstance(task_data["model"], dict):
                            glb_url = task_data["model"].get("url")
                        elif "result" in task_data:
                            result = task_data["result"]
                            if isinstance(result, dict):
                                glb_url = result.get("url") or result.get("model_url")
                            elif isinstance(result, str):
                                glb_url = result
                        elif "url" in task_data:
                            glb_url = task_data["url"]
                        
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
                    
                    elif status in ["failed", "FAILED", "error", "ERROR"]:
                        error_msg = task_data.get('error', {}).get('message', task_data.get('message', '未知错误'))
                        print(f"\n  ✗ {image_name} 任务失败: {error_msg}")
                        failed_tasks.add(task_id)
                        pbar.update(1)
                    
                    # PENDING, IN_PROGRESS, PROCESSING 等状态，继续等待
                
                except Exception as e:
                    print(f"\n  ✗ {image_name} 查询任务失败: {e}")
            
            if len(completed_tasks) + len(failed_tasks) < len(task_mapping):
                time.sleep(wait_time_seconds)
    
    # 返回结果
    return {
        "completed_tasks": completed_tasks,
        "failed_tasks": failed_tasks
    }


def submit_tripo_tasks(
    image_paths: List[str], 
    api_key: str, 
    mesh_resolution: str,
    image_optimization: bool,
    request_delay: float = 5.0
) -> Dict[str, str]:
    """
    提交任务并返回 {task_id: image_path} 映射。
    
    参数:
        request_delay: 请求间隔（秒），避免请求过快导致连接被重置
                       默认5秒，对于大图片或网络不稳定时建议增加到8-10秒
    """
    task_mapping = {}  # {task_id: image_path}
    failed_count = 0
    
    for image_path in tqdm(image_paths, desc="Submitting Tripo Tasks"):
        image_name = Path(image_path).name
        
        # 检查文件大小
        try:
            file_size_mb = os.path.getsize(image_path) / (1024 * 1024)
            if file_size_mb > 10:
                print(f"  ⚠️ {image_name} 文件较大 ({file_size_mb:.2f}MB)，可能需要更长时间...")
        except:
            pass
        
        try:
            task_id = create_image_to_3d_task(
                image_path, api_key, mesh_resolution, image_optimization
            )
            task_mapping[task_id] = image_path
            failed_count = 0  # 成功后重置失败计数
        except Exception as e:
            print(f"  ✗ {image_name} 任务创建失败: {e}")
            failed_count += 1
            
            # 如果连续失败多次，增加延迟时间
            if failed_count >= 3:
                extra_delay = 5.0
                print(f"  ⚠️ 连续失败 {failed_count} 次，增加延迟 {extra_delay} 秒...")
                time.sleep(extra_delay)
                failed_count = 0  # 重置计数
            continue
        
        # 增加请求间隔，避免连接被重置
        # 对于大文件，使用更长的延迟
        try:
            file_size_mb = os.path.getsize(image_path) / (1024 * 1024)
            if file_size_mb > 5:
                actual_delay = request_delay * 1.5  # 大文件延迟增加50%
            else:
                actual_delay = request_delay
        except:
            actual_delay = request_delay
        
        time.sleep(actual_delay)
        
    return task_mapping

# =================================================================
# 【主执行函数 - Streamlit 接口】
# =================================================================

def run_tripo_task(
    api_key: str, 
    input_folder: str, 
    output_folder: str,
    mesh_resolution: str = "standard",
    image_optimization: bool = False,
    wait_time_seconds: int = 30,
    retry_list: Union[List[str], None] = None
) -> Dict[str, Any]:
    """
    执行 Tripo Image to 3D 批量任务的主入口函数。
    
    参数:
        api_key: Tripo API 密钥。
        input_folder: 输入图片文件夹路径。
        output_folder: GLB 模型输出文件夹路径。
        mesh_resolution: 网格分辨率 ("ultra" 或 "standard")。
        image_optimization: 是否启用图像优化。
        wait_time_seconds: 轮询等待时间 (秒)。
        retry_list: 可选，如果提供，则只处理该列表中的图片路径（用于重试）。
        
    返回:
        包含成功和失败任务信息的字典。
    """
    
    print(f"\n--- 🚀 开始 Tripo 单图转 3D 任务 ---")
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
        
    # 2. 批量提交任务（使用更长的请求间隔避免连接问题）
    # 默认5秒延迟，如果仍有问题可以增加到8-10秒
    task_mapping = submit_tripo_tasks(
        image_files, api_key, mesh_resolution, image_optimization, request_delay=5.0
    )
    
    if not task_mapping:
        print("没有成功创建任何任务，退出。")
        return {"success_count": 0, "failure_count": 0}
    
    print(f"\n成功创建 {len(task_mapping)} 个任务。开始等待和轮询...")
    
    # 3. 轮询任务状态并下载
    results = process_tripo_tasks(task_mapping, api_key, output_folder, wait_time_seconds)
    completed_tasks = results["completed_tasks"]
    failed_tasks = results["failed_tasks"]
    
    # 4. 总结和失败任务保存
    success_count = len(completed_tasks)
    failure_count = len(failed_tasks)
    print("\n=== Tripo 任务完成总结 ===")
    print(f"成功: {success_count} 个")
    print(f"失败: {failure_count} 个")
    
    # 整理失败任务信息 (返回给 Streamlit，同时可以保存到文件)
    failed_image_paths = []
    for task_id in failed_tasks:
        if task_id in task_mapping:
            failed_image_paths.append(task_mapping[task_id])
    
    if failed_image_paths:
        failed_file = os.path.join(output_folder, "tripo_failed_tasks_single.json")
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
# 【示例执行入口】
# =================================================================
if __name__ == "__main__":
    TEST_CONFIG = {
        "api_key": "tcli_3306fccfd9d64043b2c744aa3380c80d",
        "input_folder": r"C:\temp\input",
        "output_folder": r"C:\temp\output\tripo_glb",
        "mesh_resolution": "standard",
        "image_optimization": False,
        "wait_time_seconds": 30
    }
    
    # run_tripo_task(**TEST_CONFIG)
    print("请配置 TEST_CONFIG 并取消注释 run_tripo_task 即可测试。")

