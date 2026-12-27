# 案例 06：对空列表求平均值时可能除以零
def average(values):
    return sum(values) / len(values)

print(average([82, 90, 76]))
print(average([]))
