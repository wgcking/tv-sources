# TV 云端源清单

自用电视直播 App 的云端源生产仓库：定时拉取公开上游 m3u，去重合并、静态过滤后产出订阅清单。

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `sources.json` | 上游订阅源列表 |
| `scripts/collect.py` | 采集 → 过滤 → 同名合并去重 → 产出清单 |
| `scripts/rules.py` | 静态过滤规则（死域/非流/噪声/广告/监控/成人等） |
| `output/live.m3u` | 产出的 m3u 订阅清单（App 远程订阅消费） |
| `output/live.json` | 同内容 JSON 存档（端上当前不消费远程 JSON） |

## 更新机制

- GitHub Actions 每 6 小时（UTC）运行一次 `scripts/collect.py`，把更新后的 `output/live.m3u`、`output/live.json` 提交回仓库。
- 标准库实现，runner 无需安装第三方依赖。

## 过滤原则

云端 runner 在海外，探活结果不能代表家宽电信网络，因此**云端不做硬探活剔除**，可达性由 App 端上后台探活兜底；云端只做静态过滤：

- 剔已知死域/占位伪流、非直播流类型（点播接口/Flash/私有私有协议线等）；
- 剔成人、购物带货、广告炒股台、游戏直播台、监控摄像头轮播；
- 编号/缩写台（CCTV1、CETV2、TVB Pearl、CGTN 等）保留；境外/外文台保留，由端上归入境外分组；
- 电影/剧集轮播台保留，端上归类收口。

## App 订阅

App 远程订阅拉取本仓库清单，三条同源出口按顺序兜底（端上按台名合并去重）：

- jsDelivr 主线：`https://cdn.jsdelivr.net/gh/wgcking/tv-sources@main/output/live.m3u`
- jsDelivr 备线：`https://jsd.onmicrosoft.cn/gh/wgcking/tv-sources@main/output/live.m3u`
- Gitee release 附件兜底：`https://gitee.com/wgcking/tv-sources/releases/download/latest/live.m3u`

> GitHub Actions 采集产出后，除提交回 GitHub 外，还经 `scripts/sync_gitee.py` 把 `live.m3u` 同步到 Gitee 固定 release（tag=v1）附件；同名附件不覆盖，脚本先删旧附件再传新附件。Gitee 私人令牌存为 Actions Secret `GITEE_TOKEN`，未配置时自动跳过 Gitee 同步。
>
> jsDelivr 对分支引用有 CDN 缓存（约 12 小时），清单更新后最长延迟半天刷新；端上内置基线兜底，订阅延迟不丢台。
