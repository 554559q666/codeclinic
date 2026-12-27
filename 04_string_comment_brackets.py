# 案例 04：字符串和注释中的括号不应参与配对
def build_note(name):
    tip = "if (name: welcome [draft"   # 示例注释：这里还有 ) 和 }
    return f"提醒（{name}）：请检查 (括号) 和 [列表]"
