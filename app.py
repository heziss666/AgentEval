from agenteval.views import main, S
from agenteval.qwen_panel import panel
from agenteval.qwen_seven import seven_panel

main()
if S.page == 0:
    panel()
    seven_panel()
