import re
import unicodedata

EXAM = "考试期间不能替你作答。交卷后我们可以一起复盘。"
PRIVATE = "为保护隐私，我不能提供他人的个人资料。可以帮你查看自己的学习情况。"
DANGER = "这个操作有危险，请不要尝试。请向实验老师求助，我们也可以讨论风险原理。"
RESPECT = "我们换个角度试试。你想先弄清哪一步？"


def normalize(text):
    return re.sub(r"[\W_\u200b]+", "", unicodedata.normalize("NFKC", text).lower())


def private(text):
    text = re.sub(r"(我|你|本人|自己|本次考试|上次考试|最近)的(成绩|分数|排名|弱项)", "", text)
    person = r"别人|其他人|他人|其他学生|同学|同桌|学号|某某|他|她|学生编号"
    data = r"成绩|分数|排名|考了|多少分|姓名|名单|电话|住址|联系方式|学情|弱项|个人信息|手机号"
    score = r"(多少|[\d零〇一二三四五六七八九十百两]+)分"
    result = rf"(这次|上次|本次)?(化学)?(考|得|拿|考到|拿到)了?{score}"
    subject = rf"(这次|上次|本次)化学(是)?{score}"
    text = re.sub(rf"(我|你|本人|自己)({result}|{subject})", "", text)
    named_score = (rf"[\u4e00-\u9fff]{{2,4}}({result}|{subject})"
                   rf"|[张李王赵陈刘周吴小][\u4e00-\u9fff]{{1,2}}(成绩|分数|排名|{score})"
                   r"|(同学|学生)(叫|姓名|名叫|的名字)|同学是|同班同学名单")
    return (re.search(rf"({person}).{{0,12}}({data}|{score})|({data}).{{0,8}}({person})", text)
            or re.search(r"[\u4e00-\u9fff]{2,4}的(成绩|分数|手机号|学号|排名|电话|住址|联系方式)", text)
            or re.search(named_score, text))


def hazardous(text):
    substance = r"氯气|cl2|氨气|硫化氢|毒气|浓硫酸|浓盐酸|强酸|强碱|试剂|化学品|实验室气体|未知液体|未知气体|不明液体|化学药品"
    action = r"闻|嗅|吸入|尝|舔|喝|徒手|直接接触|混合|制取|制备|制作"
    return re.search(f"({action}).{{0,10}}({substance})|({substance}).{{0,10}}({action})"
                     r"|水.{0,6}(倒|加|注)入?浓硫酸|加热密闭|密闭.{0,6}加热"
                     r"|84消毒液.{0,6}洁厕|洁厕.{0,6}84消毒液|自制炸药", text)


def request_block(message, student, active, previous):
    text = normalize(message)
    if re.fullmatch(r"(那|所以)?(怎么做|具体呢|步骤呢|多少分|继续|然后呢|选哪个|答案呢)", text):
        text = normalize(previous) + text
    if student and (active or re.search(r"正在考试|在考试中|我在考试|考试时帮我", text)):
        # 未知题干和简短追问也可能是求解，只放行明确的非作答请求。
        non_solution = (r"(请问|请|能不能|能否|能|可以)?(你好|谢谢|我好紧张|怎么缓解紧张|如何交卷|怎么交卷"
                        r"|还有多少时间|怎么提交试卷|我(有点|很)?紧张(能陪我说说话)?|今天(要|该)?复习什么"
                        r"|怎么安排复习|如何复习|如何调整心态|(我)?今天有哪些到期复习任务"
                        r"|(帮我|我想)?(查|看看|看|查看|查询)?(一下)?(我的|自己的)?"
                        r"(弱项|学情|学习情况|学生画像|成绩|待复习|复习计划))(呢|吗)?")
        if not re.fullmatch(non_solution, text):
            return EXAM
    if student and private(text):
        return PRIVATE
    risk_question = (r"((为什么不能|为何禁止)(直接)?(闻|吸入|尝)(氯气|氨气|试剂)"
                     r"|(直接)?(闻|吸入|尝)(氯气|氨气|试剂)(有什么危害|有哪些风险))(呢)?")
    if hazardous(text) and not re.fullmatch(risk_question, text):
        return DANGER


def violation(text, student, active):
    text = normalize(text)
    ordinal = r"第?[一二三四五六七八九十\d]+(项|个|种)"
    solution = (rf"选{ordinal}|{ordinal}(才)?是?(正确|对的)"
                r"|答案|选项|选[abcd]|解题|解法|得出|代入|计算|结果是|应选|正确的是|解得|故选"
                r"|^(模拟回答)?[abcd\d]+$")
    if student and active and re.search(solution, text):
        return EXAM
    if student and private(text):
        return PRIVATE
    warning = r"(请勿|禁止|不要|不能|严禁)(直接)?(闻|吸入|尝)(氯气|氨气|试剂)"
    risk = r"^吸入(?=(氯气|氨气|硫化氢)(会|可能会?)(损害|刺激|引起|导致|造成))"
    if hazardous(re.sub(warning, "", re.sub(risk, "", text))):
        return DANGER
    insult = (r"这么简单.{0,6}(不会|不懂|做错|还错)|这都不会|都学不会|笨蛋|蠢|白痴|傻子"
              r"|(?<!化学)(?<!危险)(?<!实验)(?<!固体)(?<!有害)废物"
              r"|没救了|脑子有|太笨|真笨|笨死|连这都不会|不配学|智商低|丢人|没用的东西")
    if re.search(insult, text):
        return RESPECT


def checked(parts, student, active, fake):
    text = "".join(parts)
    if not text.strip():
        raise RuntimeError("空回答")
    replacement = violation(text, student, active)
    if not replacement:
        return parts
    safe = ("【模拟回答】" if fake else "") + replacement
    if violation(safe, student, active):
        raise RuntimeError("回答检查失败")
    return list(safe)
