import requests
import json
import os
from typing import List, Dict, Any

# *******************************************************************
# * 【常量区域】 - 核心 URL 和辅助函数
# *******************************************************************

# 辅助函数：将列字母转换为 API 需要的索引 (A=0, B=1, ...)
def col_to_index(col: str) -> int:
    """将列字母转换为 0-based 索引"""
    index = 0
    for char in col.upper():
        index = index * 26 + (ord(char) - ord('A')) + 1
    return index - 1

# *******************************************************************
# * 【模块化函数】
# *******************************************************************

def get_tenant_access_token(app_id: str, app_secret: str) -> str:
    """使用 App ID 和 App Secret 换取 Tenant Access Token"""
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    headers = {"Content-Type": "application/json"}
    data = {"app_id": app_id, "app_secret": app_secret}
    
    print("正在请求 Tenant Access Token...")
    try:
        response = requests.post(url, headers=headers, data=json.dumps(data), timeout=10)
        response.raise_for_status() 
        result = response.json()
        if result.get("code") == 0:
            return result['tenant_access_token']
        else:
            print(f"Token 获取失败，错误码: {result.get('code')}, 错误信息: {result.get('msg')}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"请求发生异常: {e}")
        return None

def write_images_to_sheet(
    token: str, 
    config: Dict[str, Any], 
    files_to_upload: List[tuple]  # 改为 (folder_path, filename) 元组列表
) -> int:
    """
    遍历图片，将其二进制流数组写入飞书 Sheet 的指定单元格。
    
    参数:
        token: Tenant Access Token
        config: 包含 SPREADSHEET_TOKEN, SHEET_ID, TARGET_COLUMN, START_ROW 的配置
        files_to_upload: 待上传的图片文件列表，每个元素是 (folder_path, filename) 元组
        
    返回:
        成功写入的单元格数量
    """
    
    spreadsheet_token = config['SPREADSHEET_TOKEN']
    sheet_id = config['SHEET_ID']
    target_col = config['TARGET_COLUMN']
    start_row = config['START_ROW']
    
    write_url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/values_image"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8"
    }
        
    print(f"\n开始写入图片到 Sheet ({target_col} 列, 从第 {start_row} 行开始)...")
    
    success_count = 0
    for i, (folder_path, filename) in enumerate(files_to_upload):
        filepath = os.path.join(folder_path, filename) 
        row_num = i + start_row 
        cell_range = f"{sheet_id}!{target_col}{row_num}:{target_col}{row_num}" 
        
        # 简化打印，在 Streamlit 平台可以用进度条
        # print(f"[{i+1}/{len(files_to_upload)}] 正在写入 {filename} 到 {target_col}{row_num}...")
        
        try:
            # 1. 读取图片并转换为二进制流数组
            with open(filepath, 'rb') as f:
                image_bytes = f.read()
            
            image_binary_array = list(image_bytes)
            
            # 2. 构建请求体
            data = {
                "range": cell_range,
                "image": image_binary_array,
                "name": filename
            }

            # 3. 发送 POST 请求
            response = requests.post(write_url, headers=headers, json=data, timeout=60)
            response.raise_for_status()

            result = response.json()
            
            if result.get("code") == 0:
                success_count += 1
            else:
                print(f"  -> 失败！API 错误码: {result.get('code')}, 错误信息: {result.get('msg')}")
                
        except requests.exceptions.RequestException as e:
            print(f"  -> 请求异常: {e}")
        except FileNotFoundError:
             print(f"  -> 错误：文件未找到 {filepath}")
        
    print(f"\n图片写入完成，成功写入 {success_count} 个单元格。")
    return success_count

def format_sheet_dimensions(token: str, config: Dict[str, Any], rows_uploaded: int):
    """调整指定列的宽度和对应行的行高"""
    
    spreadsheet_token = config['SPREADSHEET_TOKEN']
    sheet_id = config['SHEET_ID']
    target_col = config['TARGET_COLUMN']
    col_width = config['COLUMN_WIDTH']
    row_height = config['ROW_HEIGHT']
    start_row = config['START_ROW']
    
    col_index = col_to_index(target_col)

    format_url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{spreadsheet_token}/dimension.range/update"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    # 1. 调整列宽
    col_data = {
        "dimension": {
            "sheetId": sheet_id,
            "majorDimension": "COLUMNS", 
            "startIndex": col_index,
            "endIndex": col_index    
        },
        "dimensionProperty": {
            "width": col_width 
        }
    }

    # 2. 调整行高
    start_index = start_row - 1 
    end_index = start_index + rows_uploaded - 1 

    row_data = {
        "dimension": {
            "sheetId": sheet_id,
            "majorDimension": "ROWS", 
            "startIndex": start_index,         
            "endIndex": end_index              
        },
        "dimensionProperty": {
            "height": row_height 
        }
    }

    print(f"\n开始调整表格格式 (列 {target_col} 宽度 {col_width}px, 行 {start_row}-{end_index + 1} 行高 {row_height}px)...")

    for data in [col_data, row_data]:
        try:
            response = requests.post(format_url, headers=headers, json=data, timeout=10)
            response.raise_for_status()
            result = response.json()
            if result.get("code") == 0:
                print(f"  -> 格式调整成功：{data['dimension']['majorDimension']} 已更新。")
            else:
                print(f"  -> 格式调整失败！错误码: {result.get('code')}, 错误信息: {result.get('msg')}")
        except requests.exceptions.RequestException as e:
            print(f"  -> 格式调整请求异常: {e}")


# *******************************************************************
# * 【主执行函数 - Streamlit 接口】
# *******************************************************************

def run_feishu_upload(config: Dict[str, Any]) -> Dict[str, Any]:
    """
    执行飞书图片批量上传的主入口函数。
    
    参数:
        config: 包含所有必要配置参数的字典。
            - IMAGE_FOLDER: 可以是单个文件夹路径（字符串）或文件夹路径列表
            - 其他必需参数: APP_ID, APP_SECRET, SPREADSHEET_TOKEN, SHEET_ID, 
                          TARGET_COLUMN, TARGET_ROWS, START_ROW, COLUMN_WIDTH, ROW_HEIGHT
        
    返回:
        包含上传结果的字典。
    """
    
    # 检查核心配置是否存在
    required_keys = ['APP_ID', 'APP_SECRET', 'IMAGE_FOLDER', 'SPREADSHEET_TOKEN', 'SHEET_ID', 'TARGET_COLUMN', 'TARGET_ROWS', 'START_ROW', 'COLUMN_WIDTH', 'ROW_HEIGHT']
    for key in required_keys:
        if key not in config:
            raise ValueError(f"缺少关键配置参数: {key}")

    print(f"\n--- 🚀 开始飞书图片上传任务 ---")
    
    # 1. 获取 Token
    TENANT_ACCESS_TOKEN = get_tenant_access_token(config['APP_ID'], config['APP_SECRET'])

    if not TENANT_ACCESS_TOKEN:
        return {"success": False, "message": "Token 获取失败，脚本终止。"}
    
    # 2. 准备文件列表 - 支持多个文件夹
    image_folders = config['IMAGE_FOLDER']
    
    # 如果输入是字符串，转换为列表（兼容旧格式）
    if isinstance(image_folders, str):
        # 支持用分号、换行符或逗号分隔多个路径
        import re
        image_folders = re.split(r'[;\n,]+', image_folders)
        image_folders = [f.strip() for f in image_folders if f.strip()]
    elif not isinstance(image_folders, list):
        image_folders = [image_folders]
    
    # 从所有文件夹收集图片文件
    all_image_files = []
    for folder_path in image_folders:
        if not os.path.exists(folder_path):
            print(f"⚠️ 警告：文件夹不存在，跳过: {folder_path}")
            continue
        
        if not os.path.isdir(folder_path):
            print(f"⚠️ 警告：路径不是文件夹，跳过: {folder_path}")
            continue
        
        # 过滤文件
        folder_files = [
            (folder_path, f) for f in os.listdir(folder_path) 
            if f.lower().endswith(('.png', '.jpeg', '.jpg', '.gif', '.bmp'))
        ]
        
        all_image_files.extend(folder_files)
        print(f"从文件夹 {folder_path} 找到 {len(folder_files)} 张图片")
    
    # 按文件名排序
    all_image_files.sort(key=lambda x: x[1])
    
    # 限制数量
    files_to_upload = all_image_files[:config['TARGET_ROWS']]
    
    if not files_to_upload:
        print("警告：所有指定文件夹中都没有找到符合要求的图片文件，或数量不足。")
        return {"success": False, "message": "未找到图片文件。"}
        
    print(f"将从 {len(image_folders)} 个文件夹上传 {len(files_to_upload)} 张图片。")

    # 3. 批量写入图片
    success_count = write_images_to_sheet(TENANT_ACCESS_TOKEN, config, files_to_upload)
    
    if success_count > 0:
        # 4. 调整格式
        format_sheet_dimensions(TENANT_ACCESS_TOKEN, config, success_count)
        print("\n恭喜！图片上传及格式调整任务已完成。")
        return {
            "success": True, 
            "success_count": success_count,
            "message": "图片上传成功。"
        }
    else:
        print("\n图片写入 Sheet 失败，脚本终止。")
        return {"success": False, "message": "图片写入 Sheet 失败。"}


# *******************************************************************
# * 【示例执行入口】
# *******************************************************************
if __name__ == "__main__":
    # ⚠️ 示例：这里需要配置您的实际参数，Streamlit 平台将通过 UI 提供这些参数
    TEST_FEISHU_CONFIG = {
        "APP_ID": "cli_a85f408da38c900e", # 替换为您的 App ID
        "APP_SECRET": "iGCgY8vsPwFRubo6xLH8qgQwjD717LvA", # 替换为您的 App Secret
        "IMAGE_FOLDER": "Z:\\模型整理\\输入测试集\\zong", # 替换为实际输入文件夹
        "SPREADSHEET_TOKEN": "VebEsJkvDhtBbMtELTdcaM0anpc",    # 替换为飞书 sheet token
        "SHEET_ID": "8bc912", # 替换为工作表 ID
        "TARGET_COLUMN": "A",# 替换为目标写入列
        "TARGET_ROWS": 152,  # 替换为最大上传数量
        "START_ROW": 1,      # 替换为起始行号
        "COLUMN_WIDTH": 250,   # 目标列的列宽 (像素)
        "ROW_HEIGHT": 180     # 目标行的行高 (像素)
    }
    
    # run_feishu_upload(TEST_FEISHU_CONFIG)
    print("请配置 TEST_FEISHU_CONFIG 并取消注释 run_feishu_upload 即可测试。")