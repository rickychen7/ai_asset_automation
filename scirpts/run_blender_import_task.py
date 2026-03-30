import bpy
import os
from mathutils import Matrix, Vector
from typing import List, Dict, Any

# *****************************************************************
# * 【主执行函数 - Streamlit 平台调用接口】
# *****************************************************************

def run_blender_import_task(
    folder_path: str,
    target_z_height: float = 1.0,
    min_spacing: float = 1.5,
    file_extension: str = ".glb"
) -> Dict[str, Any]:
    """
    批量导入 GLB 文件到 Blender 场景，统一缩放高度，并按 X 轴排列。
    
    注意：此函数必须在 Blender Python 环境中运行。
    
    参数:
        folder_path: 包含 GLB 文件的文件夹路径。
        target_z_height: 目标 Z 轴高度 (米)。
        min_spacing: 模型之间的最小 X 轴间隙 (米)。
        file_extension: 要导入的文件扩展名 (默认为 .glb)。
        
    返回:
        包含执行摘要的字典。
    """
    
    print(f"\n--- 🚀 开始 Blender 批量导入任务 ---")
    print(f"输入路径: {folder_path}")
    print(f"目标高度: {target_z_height}m, 最小间距: {min_spacing}m")

    # 验证路径是否存在
    if not os.path.isdir(folder_path):
        error_msg = f"❌ 错误: 文件夹路径不存在: {folder_path}"
        print(error_msg)
        return {"success": False, "message": error_msg}

    # 存储下一个模型的起始X轴位置
    current_start_x = 0.0
    imported_count = 0
    
    # 确保没有对象被选中，以便我们可以准确追踪新导入的对象
    bpy.ops.object.select_all(action='DESELECT')

    # --- 关键排序步骤 ---
    all_files = os.listdir(folder_path)
    # 1. 过滤出所有目标扩展名的文件
    glb_files = [f for f in all_files if f.lower().endswith(file_extension.lower())]
    # 2. 排序文件列表，确保按文件名前缀顺序导入
    glb_files.sort()
    # --- 排序步骤结束 ---

    print(f"找到 {len(glb_files)} 个 {file_extension} 文件。")

    # 遍历已排序的文件列表
    for filename in glb_files:
        full_filepath = os.path.join(folder_path, filename)
        
        print(f"\n--- 导入文件: {filename} ---")
        
        objects_before = set(bpy.context.scene.objects.keys())

        # 调用 Blender 的 glTF 导入操作符
        try:
            bpy.ops.import_scene.gltf(filepath=full_filepath)
        except Exception as e:
            print(f"❌ 导入失败: {e}")
            continue
        
        # ----------------------------------------------------
        # 步骤 1: 追踪新导入的顶层对象
        # ----------------------------------------------------
        objects_after = set(bpy.context.scene.objects.keys())
        new_object_names = objects_after - objects_before
        
        # 找到新导入的对象中所有顶层对象
        imported_root_objects = [
            obj for obj in bpy.context.scene.objects 
            if obj.name in new_object_names and obj.parent is None
        ]

        if not imported_root_objects:
            print("警告: 未能找到新导入的顶层对象，跳过此文件.")
            continue
            
        # ----------------------------------------------------
        # 步骤 2: 计算原始边界框 (BBox)
        # ----------------------------------------------------
        
        min_x, max_x = float('inf'), float('-inf')
        min_z, max_z = float('inf'), float('-inf')
        
        # 收集所有网格子对象
        all_mesh_objects = []
        for root_obj in imported_root_objects:
            # 使用 root_obj.children_recursive 代替 list(root_obj.children_recursive) 以便迭代
            for obj in [root_obj] + list(root_obj.children_recursive):
                if obj.type == 'MESH':
                    all_mesh_objects.append(obj)
        
        if not all_mesh_objects:
            print("警告: 导入的模型不包含网格数据，无法缩放和定位，跳过.")
            current_start_x += min_spacing
            continue
            
        # 计算群组在世界空间中的原始BBox
        for mesh_obj in all_mesh_objects:
            world_matrix = mesh_obj.matrix_world
            for corner_array in mesh_obj.bound_box:
                corner_vector = Vector(corner_array) 
                world_corner = world_matrix @ corner_vector
                
                min_x = min(min_x, world_corner.x)
                max_x = max(max_x, world_corner.x)
                min_z = min(min_z, world_corner.z)
                max_z = max(max_z, world_corner.z)

        original_z_height = max_z - min_z
        
        # ----------------------------------------------------
        # 步骤 3: 缩放模型
        # ----------------------------------------------------
        
        scaled_x_width = 0.0
        
        if original_z_height > 0.0001: 
            scale_factor = target_z_height / original_z_height
            
            # 对所有顶层对象应用相同的缩放因子
            # 注意：原脚本只对 imported_root_objects[0] 进行了缩放。
            # 假设 glb 导入只产生一个顶层父级，我们沿用这个假设。
            scale_root = imported_root_objects[0]
            scale_root.scale *= scale_factor
            
            # 强制 Blender 更新依赖图 (重要步骤!)
            bpy.context.view_layer.update()
            
            print(f"原始Z高: {original_z_height:.4f}m, 缩放因子: {scale_factor:.4f}")

            # ----------------------------------------------------
            # 步骤 4: 计算缩放后的边界框并移动
            # ----------------------------------------------------
            
            # 重新计算缩放后的 X 轴 BBox
            new_min_x, new_max_x = float('inf'), float('-inf')
            
            for mesh_obj in all_mesh_objects:
                world_matrix = mesh_obj.matrix_world
                for corner_array in mesh_obj.bound_box:
                    corner_vector = Vector(corner_array)
                    world_corner = world_matrix @ corner_vector
                    
                    new_min_x = min(new_min_x, world_corner.x)
                    new_max_x = max(new_max_x, world_corner.x)
            
            scaled_x_width = new_max_x - new_min_x
            
            # 计算 X 轴移动量：将模型左侧对齐到 current_start_x
            translation_x = current_start_x - new_min_x
            
            # 应用 X 轴移动到所有顶层对象
            for root_obj in imported_root_objects:
                root_obj.location.x += translation_x
                
            print(f"模型定位到 X={current_start_x:.4f}m. 缩放后宽度: {scaled_x_width:.4f}m")
            
            # ----------------------------------------------------
            # 步骤 5: 更新下一个模型的起始位置
            # ----------------------------------------------------
            current_start_x += scaled_x_width + min_spacing
            
            imported_count += 1
            
        else:
            print("警告: 模型的原始 Z 轴高度为零，跳过缩放和定位更新.")
            current_start_x += min_spacing # 无法计算宽度，仅增加最小间隔
            
    # 清除场景选择
    bpy.ops.object.select_all(action='DESELECT')
    
    final_x_pos = current_start_x - min_spacing
    print(f"\n--- ✅ 所有 {imported_count} 个文件处理完成。最终模型群组结束位置: {final_x_pos:.4f} ---")
    
    return {
        "success": True, 
        "imported_count": imported_count,
        "final_x_position": final_x_pos,
        "message": f"成功导入 {imported_count} 个模型。"
    }

# ----------------------------------------------------
# ⚠️ 注意: 在 Streamlit 平台中，这个文件不会被直接运行。
# 而是由 Streamlit 动态生成一个调用 run_blender_import_task 的启动脚本，
# 并通过命令行调用 Blender 来执行它。
# ----------------------------------------------------

if __name__ == "__main__":
    # 仅在 Blender 环境中运行此部分 (即通过 blender -b -P script.py 调用)
    # 请手动设置参数或在 Streamlit 流程中设置
    
    # 示例参数
    # TEST_FOLDER = "D:\\1203nano_对比模型" 
    # run_blender_import_task(
    #     folder_path=TEST_FOLDER,
    #     target_z_height=1.0,
    #     min_spacing=1.5
    # )
    print("此脚本已改造为模块化函数 run_blender_import_task，请通过 Blender 命令行调用。")