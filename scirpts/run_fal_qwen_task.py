import os
import requests
from googleapiclient.discovery import build
from google.oauth2 import service_account
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
from typing import Dict, List, Any

# =================================================================
# 【模块化函数】
# =================================================================

def get_direct_url(file_id: str) -> str:
    """生成可公开访问的 Google Drive 下载直链"""
    return f"https://drive.google.com/uc?export=download&id={file_id}"

# --- 1. 核心 API 调用函数 ---
def edit_image_with_qwen(
    image_url: str, 
    fal_api_key: str,
    prompt_text: str,
    negative_prompt: str = "realism",
    strength: float = 0.94,
    guidance_scale: float = 4,
    num_inference_steps: int = 30,
    image_width: int = 768,
    image_height: int = 1024,
    output_format: str = "png",
    num_images: int = 1,
    enable_safety_checker: bool = True,
    acceleration: str = "regular",
    fal_edit_url: str = "https://fal.run/fal-ai/qwen-image-edit/image-to-image"
) -> Dict[str, Any]:
    """
    调用 Qwen image-to-image API
    
    参数:
        image_url: 输入图片直链
        fal_api_key: Fal API 密钥
        prompt_text: 图像编辑的提示词
        negative_prompt: 负面提示词
        其他参数: Qwen API 特有参数
    """
    
    headers_fal = {
        "Authorization": f"Key {fal_api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "prompt": prompt_text,
        "image_url": image_url,
        "negative_prompt": negative_prompt,
        "strength": strength,
        "guidance_scale": guidance_scale,
        "num_inference_steps": num_inference_steps,
        "image_size": {
            "width": image_width,
            "height": image_height
        },
        "output_format": output_format,
        "num_images": num_images,
        "enable_safety_checker": enable_safety_checker,
        "acceleration": acceleration
    }
    
    print(f"  -> 正在调用 Qwen API...")
    res = requests.post(fal_edit_url, json=payload, headers=headers_fal, timeout=300)
    res.raise_for_status()
    return res.json()


def download_image(url: str, save_path: str) -> bool:
    """下载图片，添加重试机制和权限检查"""
    import time
    
    res = requests.get(url, timeout=60)
    res.raise_for_status()
    
    # 尝试多次写入，处理权限问题
    max_retries = 3
    for attempt in range(max_retries):
        try:
            with open(save_path, "wb") as f:
                f.write(res.content)
            return True
        except PermissionError as e:
            if attempt < max_retries - 1:
                print(f"⚠️ 权限错误，等待1秒后重试... (尝试 {attempt + 1}/{max_retries})")
                time.sleep(1)
            else:
                print(f"❌ 无法写入文件 {save_path}: {e}")
                # 尝试删除可能存在的锁定文件
                try:
                    if os.path.exists(save_path):
                        os.remove(save_path)
                        print(f"🗑️ 已删除锁定文件: {save_path}")
                except:
                    pass
                raise e
    return False


def process_file(
    item: Dict[str, str], 
    fal_api_key: str, 
    prompt_text: str, 
    negative_prompt: str,
    output_dir: str, 
    fal_edit_url: str,
    strength: float,
    guidance_scale: float,
    num_inference_steps: int,
    image_width: int,
    image_height: int,
    output_format: str
) -> str:
    """
    处理单张图片：Drive → Qwen API → 下载
    """
    file_id = item["id"]
    filename = item["name"]

    try:
        # Step 1: 转换直链
        img_url = get_direct_url(file_id)

        # Step 2: 调用 Qwen API
        result = edit_image_with_qwen(
            img_url,
            fal_api_key,
            prompt_text,
            negative_prompt=negative_prompt,
            strength=strength,
            guidance_scale=guidance_scale,
            num_inference_steps=num_inference_steps,
            image_width=image_width,
            image_height=image_height,
            output_format=output_format,
            fal_edit_url=fal_edit_url
        )

        # Step 3: 获取输出 URL
        out_url = None
        if "images" in result and len(result["images"]) > 0:
            image_data = result["images"][0]
            if isinstance(image_data, dict) and "url" in image_data:
                out_url = image_data["url"]
            elif isinstance(image_data, str):
                out_url = image_data

        if not out_url:
            return f"⚠️ No output URL found for {filename}. API Response: {result}"

        # Step 4: 保存结果
        name, ext = os.path.splitext(filename)
        # Qwen 输出固定为指定格式
        if output_format == "jpeg" or output_format == "jpg":
            file_ext = ".jpg"
        elif output_format == "webp":
            file_ext = ".webp"
        else:
            file_ext = ".png"
        
        save_path = os.path.join(output_dir, f"{name}_qwen_out{file_ext}")
        
        # 检查目录权限
        if not os.access(output_dir, os.W_OK):
            return f"❌ Failed on {filename}: 没有写入权限到目录 {output_dir}"
        
        download_image(out_url, save_path)
        return f"✅ {filename} → {save_path}"

    except Exception as e:
        return f"❌ Failed on {filename}: {e}"


# --- 2. 主执行函数（集成 Streamlit 的接口） ---
def run_fal_qwen_task(
    fal_api_key: str, 
    gdrive_folder_id: str, 
    output_dir: str, 
    prompt_text: str,
    credentials_file: str,
    negative_prompt: str = "realism",
    strength: float = 0.94,
    guidance_scale: float = 4,
    num_inference_steps: int = 30,
    image_width: int = 768,
    image_height: int = 1024,
    output_format: str = "png",
    fal_edit_url: str = "https://fal.run/fal-ai/qwen-image-edit/image-to-image",
    max_workers: int = 5
) -> Dict[str, Any]:
    """
    执行 Fal Qwen Image Edit 批量编辑任务的主入口函数。
    
    参数:
        fal_api_key: Fal API 密钥。
        gdrive_folder_id: Google Drive 文件夹 ID。
        output_dir: 结果保存的本地路径。
        prompt_text: 编辑的提示词。
        credentials_file: Google Drive 服务账户凭证路径。
        negative_prompt: 负面提示词。
        strength: 编辑强度 (0-1)。
        guidance_scale: 引导强度。
        num_inference_steps: 推理步数。
        image_width: 输出图片宽度。
        image_height: 输出图片高度。
        output_format: 输出格式 ("png", "jpeg", "webp")。
        fal_edit_url: (可选) Fal API 端点。
        max_workers: (可选) 并行线程数。
        
    返回:
        包含成功和失败任务信息的字典。
    """
    
    print(f"\n--- 🚀 开始 Fal/Qwen 编辑任务 ---")
    print(f"输出路径: {output_dir}")
    print(f"图片尺寸: {image_width}x{image_height}")
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)

    # ==== Google Drive API 认证 ====
    SCOPES = ['https://www.googleapis.com/auth/drive.readonly']
    try:
        creds = service_account.Credentials.from_service_account_file(
            credentials_file, scopes=SCOPES)
        service = build('drive', 'v3', credentials=creds)
    except Exception as e:
        print(f"❌ Google Drive 认证失败: {e}")
        return {"success_count": 0, "failure_count": 0, "details": {"auth_error": str(e)}}
    
    # 获取 Drive 文件列表 (支持分页)
    try:
        all_files = []
        page_token = None
        
        while True:
            query_params = {
                'q': f"'{gdrive_folder_id}' in parents and mimeType contains 'image/'",
                'fields': "nextPageToken, files(id, name, mimeType)",
                'pageSize': 1000
            }
            if page_token:
                query_params['pageToken'] = page_token
            
            results = service.files().list(**query_params).execute()
            files = results.get('files', [])
            all_files.extend(files)
            
            page_token = results.get('nextPageToken')
            if not page_token:
                break
        
        files = all_files
    except Exception as e:
        print(f"❌ Google Drive 文件列表获取失败: {e}")
        return {"success_count": 0, "failure_count": 0, "details": {"list_error": str(e)}}
        
    print(f"找到 {len(files)} 张图片，开始多线程处理...")

    # ==== 多线程 + 进度条 执行任务 ====
    success_count = 0
    failure_count = 0
    
    # 将需要传递给 process_file 的固定参数打包
    process_args = (
        fal_api_key, prompt_text, negative_prompt, output_dir, fal_edit_url,
        strength, guidance_scale, num_inference_steps, image_width, image_height, output_format
    )
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(process_file, item, *process_args): item for item in files
        }
        for future in tqdm(as_completed(futures), total=len(futures), desc="Processing Fal/Qwen"):
            result_msg = future.result()
            print(result_msg)
            if result_msg.startswith("✅"):
                success_count += 1
            else:
                failure_count += 1

    print(f"\n--- ✅ Fal/Qwen 编辑任务完成总结 ---")
    print(f"成功: {success_count} 个")
    print(f"失败: {failure_count} 个")
    
    return {
        "success_count": success_count,
        "failure_count": failure_count,
        "output_dir": output_dir # 方便后续流程使用
    }


# --- 3. 示例执行入口 (仅用于测试，平台集成时移除) ---
if __name__ == "__main__":
    # 请在这里填入您的实际参数进行测试
    TEST_CONFIG = {
        "fal_api_key": "efad19c5-8107-4a99-9368-9886231582ea:83ee0e742d71d0ccbbe7245160531a82",
        "gdrive_folder_id": "YOUR_FOLDER_ID",
        "output_dir": r"C:\temp\output\qwen_images",
        "prompt_text": "A 3D render of a joyful and cheerful cartoon character head...",
        "credentials_file": r"D:\still-lamp-473103-e1-3eb7f88fd499.json",
        "negative_prompt": "realism",
        "strength": 0.94,
        "guidance_scale": 4,
        "num_inference_steps": 30,
        "image_width": 768,
        "image_height": 1024,
        "output_format": "png"
    }
    
    # ⚠️ 注意: 在实际平台中，这些参数将由 Streamlit 界面提供
    
    # run_fal_qwen_task(**TEST_CONFIG)
    print("请在上方配置 TEST_CONFIG 并取消注释 run_fal_qwen_task 即可测试。")
