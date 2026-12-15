"""Render only user-visible test inputs; never inject reference answers.

The research context of the test author is not a default user profile.
"""


def render_question(question, user_context=None):
    if not isinstance(question, str) or not question.strip():
        raise ValueError('测试问题不能为空')
    if user_context is not None and not isinstance(user_context, dict):
        raise ValueError('用户背景必须显式提供为字段')
    goal = (user_context or {}).get('research_goal', '')
    if not isinstance(goal, str):
        raise ValueError('课题背景必须为文字')
    goal = goal.strip()
    rendered = question.strip()
    if goal:
        rendered = ('用户本轮明确提供的背景（仅作任务条件，不是文献证据）：\n'
                    + goal + '\n\n本轮问题：\n' + rendered)
    if len(rendered) > 6000:
        raise ValueError('背景与问题合计超过6000字符，请缩短输入；未静默截断背景')
    return rendered


def question_from_case(case):
    """No shared research_context, judge fields, or future turns are read."""
    return render_question(case['question'], case.get('user_context'))
