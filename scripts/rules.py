# -*- coding: utf-8 -*-
"""云端采集静态规则（从端上 ChannelRepository 与本机探活脚本迁移）。

说明：云端 runner 在海外，探活结果不能代表家宽电信网络，因此这里只做静态规则过滤，
不做硬探活剔除；明显死域、非流类型、噪声/成人/购物/广播类条目在此剔除，
归类与白名单收口仍由 App 端上完成，避免云端误杀内网线路导致丢台。
"""
import re
import html
from urllib.parse import unquote

# ---- 已知不可达 / 占位 / 伪流的域名或 IP 片段（命中即剔）----
KNOWN_DEAD = [
    "ottrrs.hl.chinamobile.com", "38.75.136.137", "74.91.26.218", "sagrad.org",
    "204.12.221.218", "kkk.888.3116598.xyz", "cdn5.163189.xyz", "175.24.134.198",
    "110.40.170.5", "cdn.metvbox.stream", "live.264788.xyz", "my9.ltd",
    "10.fast.hidns.vip", "cdn.qd.je", "piccpndali.v.myalicdn.com", "120.76.248.139",
    "iptv.catvod.com", "php.jdshipin.com", "newcntv.qcloudcdn.com", "hlscdn.liangtv.cn",
    "0472.org", "satellitepull.cnr.cn", "221.7.49.226", "223.78.65.165", "222.169.85.8",
    "qingting.fm", "radio.pull.hebtv.com", "clzhpd", "58.56.162.102",
    "d2e1asnsl7br7b.cloudfront.net", "wcetv.com", "livepull-tcms.sztv.com.cn",
    "192.151.150.154", "107.150.60.122", "173.208.212.130", "47.97.252.137",
    "198.204.228.26", "111.61.236.247", "63.141.230.178", "61.221.215.25",
    "62.210.89.250", "104.152.209.49", "114.228.118.207", "dassby.qqff.top",
    "198.204.240.250", "8.134.101.151", "173.208.234.146", "45.165.82.19",
    "69.30.245.50", "go.bkpcp.top", "cdnbarinas.tvzamora.com", "live.eac-news.com",
    "myip.pdtvhd.com", "r.eu.cdn-redge.media", "xykt-fix.github.io", "221.226.51.220",
    "116.237.170.51", "31.43.191.125", "36.110.54.118", "61.136.172.236",
    "222.90.21.30", "183.250.156.180", "218.13.170.98", "111.56.120.88",
    "27.22.119.39", "59.110.175.70", "tsl.9kds.com",
]

# ---- 非直播流类型：点播/网页接口/Flash/带鉴权头或签名参数（命中即剔）----
NON_STREAM_MARKERS = [
    ".swf", ".mp4", ".php", "/tv/home", "catvod", "api.php", "iptv.php",
    "diai/live_iptv", "@@referer", "usign=", "referer=", "accountinfo", "guardenc",
    "otttv.", "x-guid", "/rtp/", "/udp/", "/pltv/", "msisdn=", "restream/",
]

# ---- 购物/带货轮播域名或路径片段 ----
SHOPPING_URL_MARKERS = [
    "jiayougw", "fengshanggw", "gwpd", "xatv6", "scgctvshow.sctv.com",
    "jiayougouwu", "fengshanggouwu", "gouwupd",
    "35848.hlsplay.aodianyun.com/guangdianyun_35848/tv_channel_354",
    "183.94.146.79:9901/tsfile/live/1015_1", "120.238.84.45:9901/tsfile/live/1090_1",
    "183.11.239.36:808/hls/97/", "39.165.39.49:85/tsfile/live/1090_1",
    "183.11.239.36:808/hls/21/", "183.11.239.36:808/hls/95/",
    "183.11.239.36:808/hls/98/", "183.11.239.36:808/hls/99/",
    "183.11.239.36:808/hls/157/", "183.11.239.36:808/hls/141/",
    "183.11.239.36:808/hls/122/", "61.138.99.166:10080/hls/17/",
    "by4.nty.tv189.cn/live/tm-yszgjy1-4000k",
    "120.238.94.82:9901/tsfile/live/1011_1", "183.62.8.58:50085/tsfile/live/1002_1",
    "218.77.84.102:85/tsfile/live/149/2005_1",
]

# ---- 外文/海外污染流域名（订阅条目可能错标成 CCTV 等污染国内台）----
FOREIGN_STREAM_MARKERS = [
    "amagi.tv", "cdn-redge.media", "tvzamora.com", "145.239.5.177", "45.165.82.19",
]

# ---- 噪声频道名称关键词（广告/游戏/解说/动漫/购物/音乐/广播/图文）----
JUNK_NAME_KEYWORDS = [
    "支持作者", "赞助", "推广", "广告", "公众号", "客服", "subscribe", "打赏", "感谢观看",
    "扫码", "二维码", "更新时间", "作者", "微信",
    "斗鱼", "虎牙", "b站", "王者荣耀", "英雄联盟", "和平精英", "原神", "绝地求生", "穿越火线",
    "第五人格", "金铲铲", "永劫无间", "dota", "qq飞车", "jj斗地主", "梦幻西游", "我的世界",
    "使命召唤", "无畏契约", "街霸", "跑跑卡丁车", "云顶之弈", "游戏风云",
    "解说",
    "动漫", "动画", "卡通", "七龙珠", "哆啦a梦", "喜羊羊", "猫和老鼠", "灌篮高手",
    "航海王", "中华小当家", "卡酷", "炫动", "嘉佳卡通", "龙华卡通",
    "购物", "乐购", "shopping", "shop channel", "直播带货", "品牌直销", "电视购物",
    "居家购物", "风尚购物", "家有购物", "星空购物",
    "拍卖", "玉器", "珠宝", "钱币", "邮票", "名酒", "滋补", "保健品", "药品直销",
    "音乐之声", "石榴音乐",
    "广播", "收音机", "radio", "百事通", "图文频道", "图文台",
    # 炒股/带货广告台、监控摄像头轮播
    "点掌", "耀才", "商务资讯",
    "大桥", "水长城", "定海神针", "摄像头", "南浦大桥",
]

# ---- 成人/色情品类，底线不收录 ----
ADULT_MARKERS = ["adult", "xxx", "porn"]

# ---- 噪声分组（购物/天气轮播）----
NOISE_GROUP_MARKERS = ["shop", "shopping", "weather", "购物", "天气"]

# ---- 端上支持的流协议（p2p/rtmp/udp/rtp 等无播放器扩展，剔除）----
STREAM_SCHEME = re.compile(r"^(https?|rtsp)://", re.I)

# 有限繁简归一（去重键用，不改展示名）
_TRAD2SIM = str.maketrans({
    "頻": "频", "綜": "综", "電": "电", "視": "视", "衛": "卫", "聞": "闻",
    "鄉": "乡", "黨": "党", "經": "经", "濟": "济", "兒": "儿", "臺": "台",
    "體": "体", "東": "东", "廣": "广", "寧": "宁", "遼": "辽", "齊": "齐",
    "魯": "鲁", "贛": "赣", "晉": "晋", "陝": "陕", "閩": "闽", "蘇": "苏",
    "滬": "沪", "粵": "粤", "華": "华", "國": "国", "長": "长", "樂": "乐",
    "農": "农", "業": "业", "圖": "图", "書": "书", "館": "馆",
})


def trad2sim(name: str) -> str:
    return name.translate(_TRAD2SIM)


def clean_name(name: str) -> str:
    """URL 解码 → HTML 实体解码 → 去码率后缀/方括号/罗马数字，压缩空白。"""
    n = unquote(name)
    n = html.unescape(n)
    n = re.sub(r"\(\s*\d{3,4}[pi]\s*\)", "", n, flags=re.I)
    n = re.sub(r"\[[^\]]*\]", "", n)
    n = re.sub(r"\b\d{3,4}[pi]\b", "", n, flags=re.I)
    n = re.sub(r"[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]", "", n)
    n = re.sub(r"\(\s*\)", "", n)
    return re.sub(r"\s+", " ", n).strip()


# 无效台名：流文件名/编号/鉴权串（EXTINF 缺名时的回退残留）
_INVALID_NAME = re.compile(r"^\.?(m3u8|mp4|flv|ts|avi)(\?.*)?$", re.I)
_FILE_SUFFIX = re.compile(r"\.(m3u8|mp4|flv|ts|avi)(\?|$)", re.I)
_AUTH_PARAM = re.compile(r"(auth_key|authid|usign|token|key|playlive)\s*=", re.I)
_HASH_NAME = re.compile(r"^[0-9a-f][0-9a-f_\-]{5,}$", re.I)


def invalid_name(name: str) -> bool:
    n = name.strip()
    if not n:
        return True
    if n.startswith("."):
        return True
    if _INVALID_NAME.match(n):
        return True
    if _FILE_SUFFIX.search(n):
        return True
    if _AUTH_PARAM.search(n):
        return True
    if _HASH_NAME.match(n):
        return True
    # 注：编号/缩写名（CCTV1、CETV2、TVB Pearl、CGTN 等）保留，不要求含中文；
    # 端上基线白名单与归类负责收口。
    return False


def norm_key(name: str) -> str:
    """同名合并键：繁简归一、去标点与空白、小写、去央视/外语前缀。"""
    n = trad2sim(name)
    n = re.sub(r"[^\w\u4e00-\u9fa5]", "", n.lower())
    n = re.sub(r"^(cctv|cgtn|央视|中央电视台)", "", n)
    return n


def junk_url(url: str) -> bool:
    l = url.lower()
    if not STREAM_SCHEME.match(url):
        return True
    return any(x in l for x in KNOWN_DEAD + NON_STREAM_MARKERS +
              SHOPPING_URL_MARKERS + FOREIGN_STREAM_MARKERS)


def junk_name(name: str) -> bool:
    n = name.lower()
    if any(x in n for x in ADULT_MARKERS):
        return True
    if any(x in n for x in JUNK_NAME_KEYWORDS):
        return True
    # 纯日期/时间戳或纯数字分隔符（如 20261223 07:59、12:30），非频道名
    if re.fullmatch(r"[0-9\s:./\-]+", n) and re.search(r"\d", n):
        return True
    return False


def junk_group(group: str) -> bool:
    g = (group or "").lower()
    return any(x in g for x in NOISE_GROUP_MARKERS)
