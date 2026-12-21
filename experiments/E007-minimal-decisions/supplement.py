"""Two independent post-study blocks. Change the tool contract text only."""
import collect
import cases
import oracle

GAP = '这单只加全员自动更新那句话。建议离线保留说明的那句话删去，其他仍取本单已提交版。'
DESCRIPTION = ('按所选输入交付。content 会在本次操作内核验旧包，匹配就用旧包，否则新建并核验。'
               '成功返回来源、处理方式、摘要、核验项和边界。')


def explicit(arm):
    schema = cases.tools(arm)
    schema[1]['function']['description'] = DESCRIPTION
    return schema


def setup():
    cases.NOTES['gap'] = GAP
    oracle.WANTED['gap'] = None
    collect.QUEUE = [(arm,k) for k in ('fit','miss','edit','gap') for arm in 'DE']
    collect.tools = explicit
    collect.FILES += ('supplement.py','followup.md')


if __name__ == '__main__':
    setup()
    collect.main()
