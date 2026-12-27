# 案例 08：结构完整的平均分函数
def average(values):
    if not values:
        return 0.0
    return sum(values) / len(values)

scores = [88, 92, 79]
print(f"平均分：{average(scores):.1f}")
