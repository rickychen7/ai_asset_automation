import os
import requests
import json 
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
def edit_image(
    image_urls: List[str], 
    fal_api_key: str, 
    prompt_text: str, 
    aspect_ratio: str, 
    fal_edit_url: str,
    num_images: int = 1,
    resolution: str = "1K",
    output_format: str = "png"
) -> Dict[str, Any]:
    """
    调用 fal-ai nano-banana-pro edit 接口，支持多张图片输入。
    
    参数:
        image_urls: 输入图片直链列表（1-5张）
        fal_api_key: Fal API 密钥
        prompt_text: 图像编辑的提示词
        aspect_ratio: 目标输出比例 (e.g., "16:9", "auto")
        fal_edit_url: Fal API 端点 URL
        num_images: 生成图片数量 (默认: 1)
        resolution: 分辨率 ("1K", "2K", "4K", 默认: "1K")
        output_format: 输出格式 ("jpeg", "png", "webp", 默认: "png")
    """
    
    # 限制最多5张图片
    if len(image_urls) > 5:
        raise ValueError(f"最多支持5张图片输入，当前提供了 {len(image_urls)} 张")
    
    headers_fal = {
        "Authorization": f"Key {fal_api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "prompt": prompt_text,
        "image_urls": image_urls,
        "aspect_ratio": aspect_ratio,
        "num_images": num_images,
        "resolution": resolution,
        "output_format": output_format
    }
    
    print(f"  -> 正在调用 Fal Nano Banana Pro API (输入 {len(image_urls)} 张图片, 生成 {num_images} 张, 分辨率: {resolution})...")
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


def process_file_group(
    file_group: List[Dict[str, str]], 
    fal_api_key: str, 
    prompt_text: str, 
    aspect_ratio: str, 
    output_dir: str, 
    fal_edit_url: str,
    num_images: int = 1,
    resolution: str = "1K",
    output_format: str = "png"
) -> str:
    """
    处理一组图片（按前缀分组）：Drive → fal-ai → 下载
    现在接收所有必要的参数
    
    参数:
        file_group: 图片文件列表（同一前缀的一组图片）
    """
    if not file_group:
        return "❌ 文件组为空"
    
    # 使用第一张图片的文件名作为基础名称
    first_file = file_group[0]
    base_filename = first_file["name"]
    name, ext = os.path.splitext(base_filename)
    
    # 提取前缀（例如：001_1.png -> 001）
    prefix = name.rsplit('_', 1)[0] if '_' in name else name

    try:
        # Step 1: 转换所有图片的直链
        img_urls = [get_direct_url(item["id"]) for item in file_group]
        
        print(f"  处理前缀 '{prefix}' 的 {len(img_urls)} 张图片: {[item['name'] for item in file_group]}")

        # Step 2: 调用 fal.ai (传入所有图片URL)
        result = edit_image(
            img_urls, 
            fal_api_key, 
            prompt_text, 
            aspect_ratio, 
            fal_edit_url,
            num_images=num_images,
            resolution=resolution,
            output_format=output_format
        )

        # Step 3: 获取输出 URL（nano-banana-pro 可能生成多张图片）
        output_files = []
        if "images" in result and len(result["images"]) > 0:
            for idx, image_data in enumerate(result["images"]):
                out_url = None
                # 兼容不同的响应格式
                if isinstance(image_data, dict):
                    out_url = image_data.get("url") or image_data.get("image_url")
                elif isinstance(image_data, str):
                    out_url = image_data
                
                if out_url:
                    # 根据 output_format 确定文件扩展名
                    if output_format == "jpeg" or output_format == "jpg":
                        file_ext = ".jpg"
                    elif output_format == "webp":
                        file_ext = ".webp"
                    else:
                        file_ext = ".png"
                    
                    # 如果生成多张图片，添加索引后缀
                    if num_images > 1:
                        save_path = os.path.join(output_dir, f"{prefix}_out_{idx+1}{file_ext}")
                    else:
                        save_path = os.path.join(output_dir, f"{prefix}_out{file_ext}")
                    
                    # 检查目录权限
                    if not os.access(output_dir, os.W_OK):
                        return f"❌ Failed on prefix '{prefix}': 没有写入权限到目录 {output_dir}"
                    
                    download_image(out_url, save_path)
                    output_files.append(save_path)
        
        if not output_files:
            return f"⚠️ No output URL found for prefix '{prefix}'. API Response: {result}"
        
        if len(output_files) == 1:
            return f"✅ {prefix} ({len(file_group)} 张输入) → {output_files[0]}"
        else:
            return f"✅ {prefix} ({len(file_group)} 张输入) → {len(output_files)} 张输出: {', '.join(output_files)}"

    except Exception as e:
        return f"❌ Failed on prefix '{prefix}': {e}"


# --- 2. 主执行函数（集成 Streamlit 的接口） ---
def run_fal_nanopro_task(
    fal_api_key: str, 
    gdrive_folder_id: str, 
    output_dir: str, 
    prompt_text: str, 
    aspect_ratio: str,
    credentials_file: str,
    num_input_images: int = 1,
    num_images: int = 1,
    resolution: str = "1K",
    output_format: str = "png",
    fal_edit_url: str = "https://fal.run/fal-ai/nano-banana-pro/edit",
    max_workers: int = 5
) -> Dict[str, Any]:
    """
    执行 Fal Nano Banana Pro 批量编辑任务的主入口函数。
    
    参数:
        fal_api_key: Fal API 密钥。
        gdrive_folder_id: Google Drive 文件夹 ID。
        output_dir: 结果保存的本地路径。
        prompt_text: 编辑的提示词。
        aspect_ratio: 目标输出比例 (支持 "auto", "16:9", "1:1", "9:16" 等)。
        credentials_file: Google Drive 服务账户凭证路径。
        num_input_images: 每个任务使用的输入图片数量 (1-5)。
        num_images: 每个任务生成的图片数量 (默认: 1)。
        resolution: 分辨率 ("1K", "2K", "4K", 默认: "1K")。
        output_format: 输出格式 ("jpeg", "png", "webp", 默认: "png")。
        fal_edit_url: (可选) Fal API 端点。
        max_workers: (可选) 并行线程数。
        
    返回:
        包含成功和失败任务信息的字典。
    """
    
    # 验证输入图片数量
    if num_input_images < 1 or num_input_images > 5:
        raise ValueError(f"输入图片数量必须在 1-5 之间，当前值: {num_input_images}")
    
    print(f"\n--- 🚀 开始 Fal/Nano Banana Pro 编辑任务 ---")
    print(f"目标比例: {aspect_ratio}, 输出路径: {output_dir}")
    print(f"每个任务使用 {num_input_images} 张输入图片，生成 {num_images} 张输出图片")
    print(f"分辨率: {resolution}, 输出格式: {output_format}")
    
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
        
    print(f"找到 {len(files)} 张图片")
    
    # ==== 按前缀分组文件 ====
    import re
    from collections import defaultdict
    
    # 分组字典：{前缀: [文件列表]}
    file_groups = defaultdict(list)
    
    for file in files:
        filename = file["name"]
        name, ext = os.path.splitext(filename)
        
        # 尝试匹配格式：前缀_数字.扩展名 (例如: 001_1.png, 001_2.png)
        match = re.match(r'^(.+?)_(\d+)$', name)
        if match:
            prefix = match.group(1)
            index = int(match.group(2))
            file_groups[prefix].append((index, file))
        else:
            # 如果没有匹配到格式，使用文件名作为前缀（单图模式）
            file_groups[name].append((0, file))
    
    # 对每个前缀的文件按索引排序，并限制数量
    processed_groups = []
    for prefix, file_list in file_groups.items():
        # 按索引排序
        sorted_files = sorted(file_list, key=lambda x: x[0])
        
        # 如果选择单图模式，每个文件单独处理
        if num_input_images == 1:
            for _, file_item in sorted_files:
                processed_groups.append([file_item])
        else:
            # 多图模式：只取前 num_input_images 张
            selected_files = [f[1] for f in sorted_files[:num_input_images]]
            
            if len(selected_files) >= num_input_images:
                # 如果数量足够，则处理
                processed_groups.append(selected_files)
            elif len(selected_files) > 0:
                # 如果某个前缀的图片数量不足但大于0，根据用户选择决定是否处理
                # 这里选择跳过，因为数量不匹配
                print(f"⚠️ 前缀 '{prefix}' 只有 {len(selected_files)} 张图片，少于要求的 {num_input_images} 张，跳过")
    
    print(f"按前缀分组后，共 {len(processed_groups)} 个任务组")
    
    if not processed_groups:
        print("⚠️ 没有找到符合条件的文件组")
        return {"success_count": 0, "failure_count": 0, "output_dir": output_dir}

    # ==== 多线程 + 进度条 执行任务 ====
    success_count = 0
    failure_count = 0
    
    # 将需要传递给 process_file_group 的固定参数打包
    process_args = (fal_api_key, prompt_text, aspect_ratio, output_dir, fal_edit_url, num_images, resolution, output_format)
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(process_file_group, file_group, *process_args): file_group for file_group in processed_groups
        }
        for future in tqdm(as_completed(futures), total=len(futures), desc="Processing Fal/Nano Pro"):
            result_msg = future.result()
            print(result_msg)
            if result_msg.startswith("✅"):
                success_count += 1
            else:
                failure_count += 1

    print(f"\n--- ✅ Fal/Nano Banana Pro 编辑任务完成总结 ---")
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
        "output_dir": r"C:\temp\output\nanopro_images",
        "prompt_text": "A highly detailed, fully textured 3D render...",
        "aspect_ratio": "auto",
        "credentials_file": r"D:\still-lamp-473103-e1-3eb7f88fd499.json",
        "num_images": 1,
        "resolution": "1K",
        "output_format": "png"
    }
    
    # ⚠️ 注意: 在实际平台中，这些参数将由 Streamlit 界面提供
    
    # run_fal_nanopro_task(**TEST_CONFIG)
    print("请在上方配置 TEST_CONFIG 并取消注释 run_fal_nanopro_task 即可测试。")

