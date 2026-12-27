# 十个验收案例

这些文件是故意编写的教学样例，不应被当作可直接导入的项目模块。除 04、08 外，其余案例都至少含有一个可讨论的语法或语义问题；02、03 等文件无法通过 Python 编译，这是为了触发机械检查而不是项目代码本身报错。

| 编号 | 文件 | 机械检查 | 预期讨论重点 |
|---|---|---|---|
| 01 | `01_missing_colon.py` | 冒号异常 | `def` 函数头缺少 `:` |
| 02 | `02_unclosed_parenthesis.py` | 括号异常 | 最外层 `print(` 缺少 `)` |
| 03 | `03_bracket_type_mismatch.py` | 括号异常 | `[` 与 `)` 类型不匹配 |
| 04 | `04_string_comment_brackets.py` | 通过 | 字符串、注释、f-string 中的括号被屏蔽 |
| 05 | `05_mutable_default.py` | 通过 | 可变默认参数导致两次调用共享列表 |
| 06 | `06_empty_average.py` | 通过 | 空列表求平均值可能 `ZeroDivisionError` |
| 07 | `07_indentation_error.py` | 通过 | 缩进不足，机械检查不覆盖，需语义分析 |
| 08 | `08_correct_basic.py` | 通过 | 正确代码，模型不应硬找错误 |
| 09 | `09_nested_loop_break.py` | 通过 | 内层 `break` 不能结束外层循环 |
| 10 | `10_shadow_builtin.py` | 通过 | 局部变量遮蔽内置名 `list` |

运行示例（需先启动真实 Ollama）：

```powershell
python main.py --file examples/05_mutable_default.py
```

断网时可以用 `python tests/mock_ollama.py --port 18434` 启动协议测试替身，再设置：

```powershell
$env:CODECLINIC_HOST = "http://127.0.0.1:18434"
$env:CODECLINIC_MODEL = "mock-qwen2.5:1.5b-instruct"
python main.py --file examples/05_mutable_default.py
```

测试替身只返回预先写好的回答，用于验证协议和程序链路，不代表真实模型的语义能力。
