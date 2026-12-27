# 案例 10：自定义变量覆盖内置函数 list（语法正确，但有可维护性风险）
def make_matrix(rows, cols):
    list = [[0 for _ in range(cols)] for _ in range(rows)]
    list[0][0] = 1
    return list

matrix = make_matrix(2, 3)
print(matrix)
