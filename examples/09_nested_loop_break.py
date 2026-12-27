# 案例 09：内层 break 不能直接跳出外层循环
def find_pairs(groups, target):
    hits = []
    for group in groups:
        for value in group:
            if value == target:
                break
        hits.append(group)
    return hits

print(find_pairs([[1, 2], [3, 4]], 3))
