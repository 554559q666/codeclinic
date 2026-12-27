# 案例 05：可变列表作为默认参数（语法正确，存在语义风险）
def collect(item, bucket=[]):
    bucket.append(item)
    return bucket

first = collect("A")
second = collect("B")
print(first, second)
