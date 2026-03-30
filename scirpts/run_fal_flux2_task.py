import os
import requests
from googleapiclient.discovery import build
from google.oauth2 import service_account
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
from typing import Dict, Any

# =================================================================
# 【模块化函数】
# =================================================================

def get_direct_url(file_id: str) -> str:
    """生成可公开访问的 Google Drive 下载直链"""
    return f"https://drive.google.com/uc?export=download&id={file_id}"




# --- 1. 核心 API 调用函数 ---
def edit_image_with_flux2(
    image_url: str, 
    fal_api_key: str, 
    prompt_text: str,
    fal_edit_url: str = "https://fal.run/fal-ai/flux-2/edit",
    num_inference_steps: int = 28, 
    guidance_scale: float = 2.5,
    num_images: int = 1,
    output_format: str = "png",
    seed: int = None,
    acceleration: str = "regular",
    enable_prompt_expansion: bool = False,
    enable_safety_checker: bool = True,
    image_size: str = None
) -> Dict[str, Any]:
    """
    调用 fal flux-2/edit API（单图）
    
    参数:
        image_url: 输入图片直链
        fal_api_key: Fal API 密钥
        prompt_text: 图像编辑的提示词
        fal_edit_url: Fal API 端点 URL
        其他参数: Flux 2 特有的参数
    """
    headers_fal = {
        "Authorization": f"Key {fal_api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "image_urls": [image_url],  # flux-2/edit 使用 image_urls (数组，最多3张)
        "prompt": prompt_text,
        "num_inference_steps": num_inference_steps,
        "guidance_scale": guidance_scale,
        "num_images": num_images,
        "output_format": output_format,
        "acceleration": acceleration,
        "enable_prompt_expansion": enable_prompt_expansion,
        "enable_safety_checker": enable_safety_checker
    }
    
    # 如果提供了 seed，添加到 payload
    if seed is not None:
        payload["seed"] = seed
    
    # 如果提供了 image_size，添加到 payload；否则使用 API 默认值
    if image_size is not None:
        payload["image_size"] = image_size

    try:
        print(f"  -> 正在调用 Flux 2 API...")
        res = requests.post(fal_edit_url, json=payload, headers=headers_fal, timeout=300)
        res.raise_for_status()
        result = res.json()
        
        # 验证响应结构
        if "images" not in result:
            raise ValueError(f"API 响应中缺少 'images' 字段。完整响应: {result}")
        if not isinstance(result["images"], list) or len(result["images"]) == 0:
            raise ValueError(f"API 响应中 'images' 为空或格式错误。完整响应: {result}")
        
        return result
    except requests.exceptions.Timeout:
        raise Exception("API 请求超时（超过300秒）")
    except requests.exceptions.HTTPError as e:
        error_detail = ""
        if e.response is not None:
            try:
                error_detail = f" 响应内容: {e.response.text[:500]}"
            except:
                pass
        raise Exception(f"API HTTP 错误 {e.response.status_code if e.response else 'unknown'}: {str(e)}{error_detail}")
    except requests.exceptions.RequestException as e:
        raise Exception(f"API 请求失败: {str(e)}")


def download_image(url: str, save_path: str) -> bool:
    """下载图片，添加重试机制和权限检查"""
    import time
    
    try:
        res = requests.get(url, timeout=60, stream=True)
        res.raise_for_status()
        
        # 尝试多次写入，处理权限问题
        max_retries = 3
        for attempt in range(max_retries):
            try:
                with open(save_path, "wb") as f:
                    for chunk in res.iter_content(chunk_size=8192):
                        f.write(chunk)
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
    except requests.exceptions.RequestException as e:
        raise Exception(f"下载图片失败: {str(e)}")
    return False


def process_file(
    item: Dict[str, str], 
    fal_api_key: str, 
    prompt_text: str, 
    output_dir: str, 
    fal_edit_url: str = "https://fal.run/fal-ai/flux-2/edit",
    num_inference_steps: int = 28,
    guidance_scale: float = 2.5
) -> str:
    """
    处理单张图片：Drive → Flux 2 Edit API → 下载
    现在接收所有必要的参数
    """
    file_id = item["id"]
    filename = item["name"]

    try:
        # Step 1: 转换直链
        img_url = get_direct_url(file_id)

        # Step 2: 调用 Flux 2 Edit API (传入所有参数)
        result = edit_image_with_flux2(
            img_url, 
            fal_api_key, 
            prompt_text, 
            fal_edit_url,
            num_inference_steps=num_inference_steps,
            guidance_scale=guidance_scale
        )

        # Step 3: 获取输出 URL
        out_url = None
        if "images" in result and len(result["images"]) > 0:
            image_data = result["images"][0]
            
            # 直接获取 url 字段（根据 API 响应，url 字段存在）
            out_url = image_data.get("url")
            
            # 如果 url 不存在或为空，尝试其他可能的字段名
            if not out_url:
                out_url = image_data.get("image_url")
            if not out_url and "urls" in image_data:
                urls = image_data.get("urls")
                if isinstance(urls, list) and len(urls) > 0:
                    out_url = urls[0]
            
            # 确保 URL 是字符串类型并去除首尾空格
            if out_url:
                if isinstance(out_url, str):
                    out_url = out_url.strip()
                else:
                    # 如果不是字符串，转换为字符串
                    out_url = str(out_url).strip()

        # 验证 URL 是否有效（必须是非空字符串）
        if not out_url or not isinstance(out_url, str) or len(out_url) == 0:
            # 添加调试信息帮助排查问题
            if "images" in result and len(result["images"]) > 0:
                image_data = result["images"][0]
                debug_info = f"image_data keys: {list(image_data.keys())}, url值: {repr(image_data.get('url'))}, url类型: {type(image_data.get('url'))}"
            else:
                debug_info = "images 字段不存在或为空"
            return f"⚠️ {filename}: 无法获取输出 URL。{debug_info}。API 响应: {result}"

        # Step 4: 保存结果
        name, ext = os.path.splitext(filename)
        # 根据 API 响应确定文件扩展名
        image_data = result["images"][0]
        content_type = (
            image_data.get("content_type") or 
            image_data.get("mime_type") or 
            image_data.get("contentType") or 
            "image/png"
        )
        content_type_lower = content_type.lower()
        if "jpeg" in content_type_lower or "jpg" in content_type_lower:
            ext = ".jpg"
        elif "webp" in content_type_lower:
            ext = ".webp"
        else:
            ext = ".png"
        
        save_path = os.path.join(output_dir, f"{name}_flux2_edit_out{ext}")
        
        # 检查目录权限
        if not os.access(output_dir, os.W_OK):
            return f"❌ Failed on {filename}: 没有写入权限到目录 {output_dir}"
        
        download_image(out_url, save_path)

        return f"✅ {filename} → {save_path}"

    except requests.exceptions.RequestException as e:
        error_detail = ""
        if hasattr(e, 'response') and e.response is not None:
            try:
                error_detail = f" (HTTP {e.response.status_code}: {e.response.text[:200]})"
            except:
                pass
        return f"❌ {filename}: 网络请求失败 - {str(e)}{error_detail}"
    except ValueError as e:
        return f"❌ {filename}: 数据格式错误 - {str(e)}"
    except Exception as e:
        import traceback
        return f"❌ {filename}: {type(e).__name__} - {str(e)}\n详细错误: {traceback.format_exc()[:300]}"


# --- 2. 主执行函数（集成 Streamlit 的接口） ---
def run_fal_flux2_task(
    fal_api_key: str, 
    gdrive_folder_id: str, 
    output_dir: str, 
    prompt_text: str,
    credentials_file: str,
    fal_edit_url: str = "https://fal.run/fal-ai/flux-2/edit",
    max_workers: int = 5,
    num_inference_steps: int = 28,
    guidance_scale: float = 2.5
) -> Dict[str, Any]:
    """
    执行 Fal Flux 2 批量编辑任务的主入口函数。
    
    参数:
        fal_api_key: Fal API 密钥。
        gdrive_folder_id: Google Drive 文件夹 ID。
        output_dir: 结果保存的本地路径。
        prompt_text: 编辑的提示词。
        credentials_file: Google Drive 服务账户凭证路径。
        fal_edit_url: (可选) Fal API 端点。
        max_workers: (可选) 并行线程数。
        num_inference_steps: (可选) 推理步数。
        guidance_scale: (可选) 引导强度。
        
    返回:
        包含成功和失败任务信息的字典。
    """
    
    print(f"\n--- 🚀 开始 Fal/Flux 2 编辑任务 ---")
    print(f"输出路径: {output_dir}")
    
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
    process_args = (fal_api_key, prompt_text, output_dir, fal_edit_url, num_inference_steps, guidance_scale)
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(process_file, item, *process_args): item for item in files
        }
        for future in tqdm(as_completed(futures), total=len(futures), desc="Processing Flux 2"):
            result_msg = future.result()
            print(result_msg)
            if result_msg.startswith("✅"):
                success_count += 1
            else:
                failure_count += 1

    print(f"\n--- ✅ Fal/Flux 2 编辑任务完成总结 ---")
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
        "output_dir": r"C:\temp\output\flux2_images",
        "prompt_text": "Convert the image to a pure white clay model render...",
        "credentials_file": r"D:\still-lamp-473103-e1-3eb7f88fd499.json",
    }
    
    # ⚠️ 注意: 在实际平台中，这些参数将由 Streamlit 界面提供
    
    # run_fal_flux2_task(**TEST_CONFIG)
    print("请在上方配置 TEST_CONFIG 并取消注释 run_fal_flux2_task 即可测试。")

