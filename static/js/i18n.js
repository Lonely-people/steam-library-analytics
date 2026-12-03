/*
 * Bilingual dictionary (zh-CN default, en fallback chain: en -> zh-CN -> key).
 *
 * Every user-visible string added to a template or script must have both
 * languages here. The chosen language is persisted in localStorage.
 */
(function () {
  "use strict";

  var DICT = {
    "zh-CN": {
      "app.title": "Steam 个人游戏库与游玩成本分析",
      "nav.library": "游戏库",
      "nav.dashboard": "总览",
      "nav.purchases": "购买记录",
      "nav.analytics": "统计分析",
      "lang.switch": "English",

      "library.title": "游戏库",
      "library.search": "搜索游戏名称",
      "library.search_btn": "搜索",
      "library.reset": "重置",
      "library.add": "手动添加游戏",
      "library.sync": "同步 Steam",
      "library.syncing": "同步中…",
      "library.filter.source": "来源",
      "library.filter.acquisition": "获取方式",
      "library.filter.include_hidden": "包含已隐藏",
      "library.any": "全部",

      "auth.login": "通过 Steam 登录",
      "auth.shared_library_note": "单用户本地库模式：切换 Steam 账号后，自动同步会将新账号的游戏合并到当前本地库，并用新账号的游玩时长覆盖两个账号共有游戏的游玩时长。",
      "auth.logout": "退出登录",
      "auth.logout_failed": "退出登录失败，请检查服务是否在运行。",
      "guest.title": "以访客身份浏览",
      "guest.body": "通过 Steam 登录后，可自动同步头像、游戏库、游玩时长与成就进度，并按商店详情补全开发商与题材。",
      "guest.purchases_note": "历史购买金额与日期无法从 Steam 自动获取，仍需在「购买记录」页导入消费历史。",
      "login.synced": "登录成功，已自动同步 {n} 款游戏。",
      "login.error_state": "登录状态已失效，请重新点击“通过 Steam 登录”。",
      "login.error_verify": "Steam 登录校验失败，请重试。",
      "login.error_profile": "无法获取 Steam 公开资料，请确认个人资料可见。",
      "login.error_profile_config": "登录未完成：服务器未配置 Steam API Key，无法获取玩家资料。",
      "login.error_privacy": "同步受阻：请将 Steam 个人资料的“游戏详情”设为公开。本地数据已保留。",
      "login.error_config": "服务器未配置 Steam API Key，无法自动同步。",
      "login.error_api_key_rejected": "Steam 拒绝了 API Key，请检查服务端 Steam API Key 配置。本地数据已保留。",
      "login.error_sync": "已登录，但游戏库同步失败；本地数据已保留。",
      "library.enrich": "补全开发商与题材",
      "library.enrich_running": "正在补全商店详情…",
      "library.enrich_status": "已处理 {done} 款，新增 {enriched} 款，剩余 {remaining} 款",
      "library.enrich_done": "补全完成，共新增 {enriched} 款游戏的题材。",
      "library.enrich_done_with_failures": "已补全 {enriched} 款游戏的题材，{failed} 款补全失败。请点击补全按钮重试。",
      "library.enrich_skipped": "本轮跳过 {count} 款：{games}。这些游戏可能没有可用的商店题材或请求失败。",
      "library.enrich_rate_limited": "Steam 商店暂时限流（429），已暂停。请稍后继续进行。",
      "library.enrich_db_error": "数据库连接中断，补全已暂停；已完成的条目已保存。请检查连接后重试。",

      "library.achievements": "同步成就进度",
      "library.achievements_running": "正在同步 Steam 成就进度…",
      "library.achievements_status": "已处理 {done} 款，更新 {updated} 款，无成就 {none} 款，剩余 {remaining} 款",
      "library.achievements_done": "成就同步完成，已更新 {updated} 款，无成就 {none} 款（已自动跳过未启动与手动游戏）。",
      "library.achievements_done_with_failures": "已更新 {updated} 款成就，无成就 {none} 款，{failed} 款获取失败，可稍后重试。",
      "library.achievements_rate_limited": "Steam 成就接口暂时限流（429），已暂停。已同步数据已保存，请稍后继续。",
      "library.achievements_db_error": "数据库连接中断，成就同步已暂停；已完成条目已保存。",

      "col.name": "游戏",
      "col.genres": "题材",
      "col.minutes": "游玩时长",
      "col.acquisition": "获取方式",
      "col.achievements": "成就进度",
      "col.purchases": "购买记录",
      "col.actions": "操作",
      "btn.edit": "编辑",
      "btn.hide": "隐藏",
      "btn.unhide": "取消隐藏",
      "btn.delete": "删除",
      "btn.save": "保存",
      "btn.cancel": "取消",
      "form.name": "游戏名称",
      "form.developer": "开发商",
      "form.acquisition": "获取方式",
      "form.records_complete": "购买记录已完整",
      "form.hidden": "隐藏",
      "form.add_title": "手动添加游戏",
      "form.edit_title": "编辑游戏",

      "status.unknown": "未知",
      "status.paid": "付费",
      "status.free_to_play": "永久免费",
      "status.free_claimed": "免费领取",
      "status.gift": "礼物",

      "achievements.none": "无成就",

      "source.steam": "Steam",
      "source.manual": "手动",

      "msg.loading": "加载中…",
      "msg.empty": "没有符合条件的游戏",
      "msg.created": "游戏已添加",
      "msg.updated": "游戏已更新",
      "msg.hidden": "游戏已隐藏",
      "msg.unhidden": "游戏已取消隐藏",
      "msg.deleted": "游戏已删除",
      "msg.sync_ok": "同步完成",
      "msg.sync_fail": "同步失败",
      "msg.confirm_delete": "确定删除这个手动游戏吗？其购买记录也会一并删除。",
      "msg.error": "操作失败",
      "msg.no_purchase": "0 条",

      "unit.minutes": "分钟",
      "unit.hours": "小时",
      "total": "共 {n} 款",

      "purchases.title": "购买记录",
      "purchases.select_game": "选择游戏",
      "purchases.all_games": "全部游戏",
      "purchases.hidden_tag": "（已隐藏）",
      "purchases.add": "新增购买记录",
      "purchases.add_title": "新增购买记录",
      "purchases.edit_title": "编辑购买记录",
      "purchases.empty": "暂无购买记录",
      "purchases.hint_unknown": "没有购买记录并不代表免费。请确认消费记录是否完整。",
      "purchases.steam_history_note": "Steam 登录只同步游戏库，不会获取历史消费金额与日期；请从账户消费历史保存页面后在此导入。",
      "purchases.steam_history_link": "打开 Steam 消费历史",

      "pcol.game": "游戏",
      "pcol.date": "购买日期",
      "pcol.amount": "金额（CNY）",
      "pcol.type": "类型",
      "pcol.status": "状态",
      "pcol.notes": "备注",
      "pcol.actions": "操作",

      "ptype.base": "基础游戏",
      "ptype.dlc": "DLC",
      "ptype.bundle": "捆绑包",
      "pstatus.paid": "已支付",
      "pstatus.refunded": "已退款",

      "form.purchase_date": "购买日期",
      "form.paid_amount": "支付金额（CNY）",
      "form.purchase_type": "类型",
      "form.purchase_status": "状态",
      "form.notes": "备注",
      "form.records_hint": "默认勾选：保存后该游戏视为消费记录完整，才会进入成本统计。",
      "cost.net_paid": "净支出",
      "cost.refunded": "已退款",
      "cost.records": "记录数",
      "cost.per_hour": "每小时成本",
      "cost.incomplete": "消费记录不完整",
      "cost.complete": "消费记录完整",

      "coststate.unknown": "消费未知",
      "coststate.free": "零成本",
      "coststate.paid": "已付费",
      "coststate.none": "未标记",

      "msg.purchase_created": "购买记录已添加",
      "msg.purchase_updated": "购买记录已更新",
      "msg.purchase_deleted": "购买记录已删除",
      "msg.confirm_purchase": "确定删除这条购买记录吗？",

      "import.open": "批量导入",
      "import.title": "批量导入购买记录",
      "import.step_source": "第 1 步：准备数据",
      "import.template_hint": "下载模板并填写，或上传/粘贴 Steam 消费历史。",
      "import.download_csv": "下载 CSV 模板",
      "import.download_json": "下载 JSON 模板",
      "import.steam_guide": "从 Steam 消费历史导出：登录 Steam 后打开账户消费历史页，逐次点击「加载更多」展开全部记录，按 Ctrl+S 保存网页，再在此上传 .html 文件。",
      "import.steam_note": "也可粘贴从消费历史页复制的表格文本，或只读脚本导出的 JSON；不会上传你的 Steam 登录信息。",
      "import.file": "选择文件（.html / .csv / .json / .txt）",
      "import.hint_label": "格式",
      "import.hint_auto": "自动识别",
      "import.hint_html": "Steam 网页 (.html)",
      "import.hint_csv": "CSV 模板",
      "import.hint_json": "JSON",
      "import.hint_text": "粘贴文本",
      "import.paste": "或粘贴文本内容",
      "import.paste_placeholder": "在此粘贴消费历史文本或 JSON",
      "import.parse": "解析并预览",
      "import.parsing": "解析中…",
      "import.step_preview": "第 2 步：核对与确认",
      "import.summary_total": "共解析 {n} 条",
      "import.summary_ready": "将导入 {n} 条",
      "import.summary_duplicate": "疑似重复 {n} 条（已默认取消勾选）",
      "import.summary_unmatched": "待绑定游戏 {n} 条",
      "import.summary_foreign": "待换算外币 {n} 条",
      "import.summary_skipped": "已自动跳过非游戏条目 {n} 条",
      "import.summary_hint": "上方数字会随下面的编辑、绑定与换算实时更新。",
      "import.skipped_detail": "钱包充值 {wallet} 条，社区市场 {market} 条",
      "import.go_library": "先去游戏库同步 Steam",
      "import.col_select": "导入",
      "import.col_raw": "原始商品",
      "import.col_game": "绑定游戏",
      "import.col_date": "购买日期",
      "import.col_amount": "人民币金额",
      "import.col_type": "类型",
      "import.col_status": "状态",
      "import.col_complete": "标记完整",
      "import.skip_row": "跳过此行",
      "import.matched": "已匹配",
      "import.ambiguous": "多个候选，请选择",
      "import.unmatched": "未在库",
      "import.duplicate_badge": "疑似重复",
      "import.duplicate_database": "库中已有",
      "import.duplicate_batch": "本批重复",
      "import.foreign_badge": "外币 {currency}",
      "import.convert_hint": "请按实际入账金额手工换算为 CNY",
      "import.unknown_currency_badge": "币种未知",
      "import.unknown_currency_hint": "无法识别该币种，请核对原始金额并手工换算为 CNY，系统不会按人民币入库",
      "import.bundle_badge": "捆绑包（本体+DLC）",
      "import.order_split_badge": "合单多件（已拆分）",
      "import.order_row": "第 {n} 项",
      "import.order_total": "订单合计 {total}：{items}",
      "import.order_hint": "该订单含多款游戏，金额已按均价均分；可按实际支付情况修改。",
      "import.summary_rows": "原始交易 {n} 行",
      "import.gift_badge": "礼物",
      "import.mark_all": "将涉及游戏标记为消费记录完整",
      "import.select_all": "全选可导入行",
      "import.select_none": "全部取消",
      "import.submit": "确认导入（{n} 条）",
      "import.submitting": "导入中…",
      "import.need_selection": "没有勾选任何可导入的行",
      "import.need_game": "请先为该行选择游戏",
      "import.need_amount": "请先填写折算后的人民币金额",
      "import.amount_invalid": "金额最多两位小数，且不能为负数",
      "import.done": "已导入 {n} 条购买记录",
      "import.warn_rounded": "金额已四舍五入到两位小数",
      "import.warn_date": "日期无法识别，请手工填写",
      "import.warn_dlc": "疑似 DLC，已预设为 DLC 类型",
      "import.warn_unreadable": "金额无法识别，请手工填写",
      "import.notes": "备注",
      "import.no_games": "本地游戏库为空，请先同步 Steam 或手动添加游戏。",

      "dash.title": "总览",
      "dash.total_games": "游戏总数",
      "dash.total_hours": "总游玩时长",
      "dash.known_spend": "已知消费",
      "dash.unstarted_rate": "未启动率",
      "dash.incomplete_cost": "消费记录不完整",
      "dash.sync_status": "最近同步",
      "dash.sync_never": "尚未同步",
      "dash.sync_success": "成功",
      "dash.sync_failed": "失败",
      "dash.sync_running": "进行中",
      "dash.view_analytics": "查看详细统计",

      "ana.title": "统计分析",
      "ana.genres": "题材游玩时长占比",
      "ana.genres_note": "多题材游戏时长按题材数均分；未分类单独显示",
      "ana.cost_rank": "每小时成本排行",
      "ana.cost_desc": "消费记录完整、支出与时长均大于 0 的游戏",
      "ana.order_expensive": "由贵到便宜",
      "ana.order_cheap": "由便宜到贵",
      "ana.idle": "付费吃灰榜",
      "ana.idle_note": "消费完整、已付费但从未启动",
      "ana.idle_total": "吃灰合计",
      "ana.zero_cost": "零成本游戏",
      "ana.zero_note": "费用确认为零，不参与付费成本排行",
      "ana.yearly": "年度消费趋势",
      "ana.yearly_note": "仅统计已记录、未退款的金额；无日期的记录不计入",
      "ana.undated": "条无日期记录未计入",
      "ana.uncategorised": "未分类",
      "ana.no_data": "暂无数据",
      "ana.per_hour": "元/小时",
      "ana.yuan": "元",
      "ana.minutes": "分钟",
      "ana.games": "款",
      "chart.hours": "小时"
    },
    "en": {
      "app.title": "Steam Library & Play-Cost Analysis",
      "nav.library": "Library",
      "nav.dashboard": "Dashboard",
      "nav.purchases": "Purchases",
      "nav.analytics": "Analytics",
      "lang.switch": "中文",

      "library.title": "Library",
      "library.search": "Search games",
      "library.search_btn": "Search",
      "library.reset": "Reset",
      "library.add": "Add game",
      "library.sync": "Sync Steam",
      "library.syncing": "Syncing…",
      "library.filter.source": "Source",
      "library.filter.acquisition": "Acquired via",
      "library.filter.include_hidden": "Include hidden",
      "library.any": "Any",

      "auth.login": "Sign in through Steam",
      "auth.shared_library_note": "Single-user local library: when you switch Steam accounts, automatic sync merges the new account’s games into the current library and replaces the playtime for games owned by both accounts with the new account’s playtime.",
      "auth.logout": "Sign out",
      "auth.logout_failed": "Sign-out failed; please check that the server is running.",
      "guest.title": "Browsing as a guest",
      "guest.body": "Sign in through Steam to sync your avatar, library, playtime and achievements automatically, and fill developer and genres from the store.",
      "guest.purchases_note": "Historical purchase amounts and dates cannot be fetched from Steam; import your purchase history on the Purchases page.",
      "login.synced": "Signed in; synced {n} games automatically.",
      "login.error_state": "Your login session expired. Please click “Sign in through Steam” again.",
      "login.error_verify": "Steam login verification failed. Please try again.",
      "login.error_profile": "Could not load your Steam public profile. Please check its visibility.",
      "login.error_profile_config": "Sign-in not completed: the server has no Steam API key configured, so the player profile could not be loaded.",
      "login.error_privacy": "Sync blocked: set your Steam profile's game details to public. Local data was kept.",
      "login.error_config": "The server has no Steam API key configured, so automatic sync is unavailable.",
      "login.error_api_key_rejected": "Steam rejected the API key. Check the server's Steam API key configuration. Local data was kept.",
      "login.error_sync": "Signed in, but the library sync failed; local data was kept.",
      "library.enrich": "Enrich metadata & genres",
      "library.enrich_running": "Fetching store details…",
      "library.enrich_status": "Processed {done}, added {enriched}, {remaining} remaining",
      "library.enrich_done": "Done: added genres for {enriched} games.",
      "library.enrich_done_with_failures": "Added genres for {enriched} games; enrichment failed for {failed} games. Click the enrichment button to retry.",
      "library.enrich_skipped": "Skipped {count} games this run: {games}. Store genres may be unavailable or requests may have failed.",
      "library.enrich_rate_limited": "The store is rate limiting (429); paused. Continue again later.",
      "library.enrich_db_error": "The database connection dropped; enrichment paused. Completed entries were saved. Restore the connection and try again.",

      "library.achievements": "Sync achievements",
      "library.achievements_running": "Syncing Steam achievements…",
      "library.achievements_status": "Processed {done}, updated {updated}, no achievements {none}, {remaining} remaining",
      "library.achievements_done": "Done: updated {updated} games, {none} without achievements (unplayed and manual games skipped).",
      "library.achievements_done_with_failures": "Updated {updated} games, {none} without achievements; {failed} failed. Click again to retry.",
      "library.achievements_rate_limited": "Steam achievements rate limit (429) reached; paused. Synced progress was saved; continue later.",
      "library.achievements_db_error": "The database connection dropped; achievement sync paused. Completed entries were saved.",

      "col.name": "Game",
      "col.genres": "Genres",
      "col.minutes": "Playtime",
      "col.acquisition": "Acquired",
      "col.achievements": "Achievements",
      "col.purchases": "Purchases",
      "col.actions": "Actions",
      "btn.edit": "Edit",
      "btn.hide": "Hide",
      "btn.unhide": "Unhide",
      "btn.delete": "Delete",
      "btn.save": "Save",
      "btn.cancel": "Cancel",
      "form.name": "Game name",
      "form.developer": "Developer",
      "form.acquisition": "Acquired via",
      "form.records_complete": "Purchase records complete",
      "form.hidden": "Hidden",
      "form.add_title": "Add a game manually",
      "form.edit_title": "Edit game",

      "status.unknown": "Unknown",
      "status.paid": "Paid",
      "status.free_to_play": "Free to play",
      "status.free_claimed": "Claimed free",
      "status.gift": "Gift",

      "achievements.none": "No achievements",

      "source.steam": "Steam",
      "source.manual": "Manual",

      "msg.loading": "Loading…",
      "msg.empty": "No games match the filters",
      "msg.created": "Game added",
      "msg.updated": "Game updated",
      "msg.hidden": "Game hidden",
      "msg.unhidden": "Game unhidden",
      "msg.deleted": "Game deleted",
      "msg.sync_ok": "Sync finished",
      "msg.sync_fail": "Sync failed",
      "msg.confirm_delete": "Delete this manual game? Its purchase records are deleted too.",
      "msg.error": "Operation failed",
      "msg.no_purchase": "0",
      "unit.minutes": "min",
      "unit.hours": "h",
      "total": "{n} games",

      "purchases.title": "Purchases",
      "purchases.select_game": "Select a game",
      "purchases.all_games": "All games",
      "purchases.hidden_tag": "(hidden)",
      "purchases.add": "Add purchase",
      "purchases.add_title": "Add a purchase record",
      "purchases.edit_title": "Edit purchase record",
      "purchases.empty": "No purchase records",
      "purchases.hint_unknown": "No records does not mean free. Confirm whether the cost data is complete.",
      "purchases.steam_history_note": "Steam sign-in syncs the library only, not past amounts or dates; save your account purchase history and import it here.",
      "purchases.steam_history_link": "Open Steam purchase history",

      "pcol.game": "Game",
      "pcol.date": "Purchase date",
      "pcol.amount": "Amount (CNY)",
      "pcol.type": "Type",
      "pcol.status": "Status",
      "pcol.notes": "Notes",
      "pcol.actions": "Actions",

      "ptype.base": "Base game",
      "ptype.dlc": "DLC",
      "ptype.bundle": "Bundle",
      "pstatus.paid": "Paid",
      "pstatus.refunded": "Refunded",

      "form.purchase_date": "Purchase date",
      "form.paid_amount": "Amount paid (CNY)",
      "form.purchase_type": "Type",
      "form.purchase_status": "Status",
      "form.notes": "Notes",
      "form.records_hint": "Checked by default: on save this game's cost data counts as complete and enters cost statistics.",
      "cost.net_paid": "Net paid",
      "cost.refunded": "Refunded",
      "cost.records": "Records",
      "cost.per_hour": "Cost per hour",
      "cost.incomplete": "Cost data incomplete",
      "cost.complete": "Cost data complete",

      "coststate.unknown": "Cost unknown",
      "coststate.free": "Zero cost",
      "coststate.paid": "Paid",
      "coststate.none": "Not marked",

      "msg.purchase_created": "Purchase added",
      "msg.purchase_updated": "Purchase updated",
      "msg.purchase_deleted": "Purchase deleted",
      "msg.confirm_purchase": "Delete this purchase record?",

      "import.open": "Import",
      "import.title": "Import purchase records",
      "import.step_source": "Step 1: prepare data",
      "import.template_hint": "Download and fill the template, or upload or paste your Steam purchase history.",
      "import.download_csv": "Download CSV template",
      "import.download_json": "Download JSON template",
      "import.steam_guide": "Export from Steam history: sign in, open your account purchase history, click \"Load more\" until everything is shown, save the page with Ctrl+S, then upload the .html file here.",
      "import.steam_note": "You can also paste table text copied from the history page, or JSON from a read-only snippet. Your Steam login is never uploaded.",
      "import.file": "Choose a file (.html / .csv / .json / .txt)",
      "import.hint_label": "Format",
      "import.hint_auto": "Detect automatically",
      "import.hint_html": "Steam page (.html)",
      "import.hint_csv": "CSV template",
      "import.hint_json": "JSON",
      "import.hint_text": "Pasted text",
      "import.paste": "Or paste text content",
      "import.paste_placeholder": "Paste purchase history text or JSON here",
      "import.parse": "Parse and preview",
      "import.parsing": "Parsing…",
      "import.step_preview": "Step 2: review and confirm",
      "import.summary_total": "{n} parsed",
      "import.summary_ready": "{n} to import",
      "import.summary_duplicate": "{n} suspected duplicates (unchecked)",
      "import.summary_unmatched": "{n} to bind to a game",
      "import.summary_foreign": "{n} foreign-currency rows",
      "import.summary_skipped": "{n} non-game entries skipped",
      "import.summary_hint": "These counts update as you edit, bind games and convert amounts below.",
      "import.skipped_detail": "{wallet} wallet top-ups, {market} market transactions",
      "import.go_library": "Sync Steam in the library first",
      "import.col_select": "Import",
      "import.col_raw": "Original item",
      "import.col_game": "Bind to game",
      "import.col_date": "Purchase date",
      "import.col_amount": "Amount (CNY)",
      "import.col_type": "Type",
      "import.col_status": "Status",
      "import.col_complete": "Mark complete",
      "import.skip_row": "Skip this row",
      "import.matched": "Matched",
      "import.ambiguous": "Multiple candidates, choose one",
      "import.unmatched": "Not in library",
      "import.duplicate_badge": "Suspected duplicate",
      "import.duplicate_database": "already in database",
      "import.duplicate_batch": "repeated in this batch",
      "import.foreign_badge": "Foreign {currency}",
      "import.convert_hint": "Convert to CNY using the amount actually charged",
      "import.unknown_currency_badge": "Unknown currency",
      "import.unknown_currency_hint": "This currency is not recognised. Check the original amount and convert it to CNY manually; it will not be booked as CNY.",
      "import.bundle_badge": "Bundle (game + DLC)",
      "import.order_split_badge": "Multi-game order (split)",
      "import.order_row": "Item {n}",
      "import.order_total": "Order total {total}: {items}",
      "import.order_hint": "This order covers several games; the total is split evenly and can be adjusted.",
      "import.summary_rows": "{n} source transactions",
      "import.gift_badge": "Gift",
      "import.mark_all": "Mark involved games as purchase records complete",
      "import.select_all": "Select all importable rows",
      "import.select_none": "Clear all",
      "import.submit": "Confirm import ({n})",
      "import.submitting": "Importing…",
      "import.need_selection": "No importable row is selected",
      "import.need_game": "Choose a game for this row first",
      "import.need_amount": "Enter the converted CNY amount first",
      "import.amount_invalid": "At most two decimals, and it cannot be negative",
      "import.done": "Imported {n} purchase records",
      "import.warn_rounded": "Amount rounded to two decimals",
      "import.warn_date": "Date not recognised; enter it manually",
      "import.warn_dlc": "Looks like DLC; pre-set to DLC type",
      "import.warn_unreadable": "Amount not recognised; enter it manually",
      "import.notes": "Notes",
      "import.no_games": "The local library is empty. Sync Steam or add a game first.",

      "dash.title": "Dashboard",
      "dash.total_games": "Games",
      "dash.total_hours": "Total playtime",
      "dash.known_spend": "Known spend",
      "dash.unstarted_rate": "Unstarted rate",
      "dash.incomplete_cost": "Cost data incomplete",
      "dash.sync_status": "Last sync",
      "dash.sync_never": "Never synced",
      "dash.sync_success": "Succeeded",
      "dash.sync_failed": "Failed",
      "dash.sync_running": "Running",
      "dash.view_analytics": "Open analytics",

      "ana.title": "Analytics",
      "ana.genres": "Playtime by genre",
      "ana.genres_note": "A multi-genre game's playtime is split evenly; uncategorised games are shown separately",
      "ana.cost_rank": "Cost per hour ranking",
      "ana.cost_desc": "Games with complete cost data, positive spend and positive playtime",
      "ana.order_expensive": "Most expensive first",
      "ana.order_cheap": "Cheapest first",
      "ana.idle": "Paid but unplayed",
      "ana.idle_note": "Complete cost data, paid, never launched",
      "ana.idle_total": "Idle spend total",
      "ana.zero_cost": "Zero-cost games",
      "ana.zero_note": "Confirmed zero cost; excluded from paid cost rankings",
      "ana.yearly": "Yearly spend",
      "ana.yearly_note": "Counts recorded, non-refunded amounts only; undated records are omitted",
      "ana.undated": "undated records omitted",
      "ana.uncategorised": "Uncategorised",
      "ana.no_data": "No data yet",
      "ana.per_hour": "CNY/hour",
      "ana.yuan": "CNY",
      "ana.minutes": "min",
      "ana.games": "games",
      "chart.hours": "hours"
    }
  };

  var STORAGE_KEY = "steam_library_lang";
  var DEFAULT_LANG = "zh-CN";
  var FALLBACK = "zh-CN";

  function getLang() {
    var saved = null;
    try {
      saved = localStorage.getItem(STORAGE_KEY);
    } catch (e) {
      saved = null;
    }
    return DICT[saved] ? saved : DEFAULT_LANG;
  }

  function setLang(lang) {
    if (!DICT[lang]) {
      return;
    }
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch (e) {
      /* storage unavailable: language only lives for this page */
    }
    document.documentElement.lang = lang;
    apply();
    document.dispatchEvent(new CustomEvent("languagechange", { detail: { lang: lang } }));
  }

  function t(key, vars) {
    var lang = getLang();
    var value = (DICT[lang] && DICT[lang][key]);
    if (value === undefined) {
      value = DICT[FALLBACK][key];
    }
    if (value === undefined) {
      return key;
    }
    if (vars) {
      Object.keys(vars).forEach(function (name) {
        value = value.replace(new RegExp("\\{" + name + "\\}", "g"), vars[name]);
      });
    }
    return value;
  }

  function apply(root) {
    var scope = root || document;
    scope.querySelectorAll("[data-i18n]").forEach(function (el) {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    scope.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) {
      el.setAttribute("placeholder", t(el.getAttribute("data-i18n-placeholder")));
    });
    scope.querySelectorAll("[data-i18n-title]").forEach(function (el) {
      el.setAttribute("title", t(el.getAttribute("data-i18n-title")));
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    apply();
    var toggle = document.getElementById("lang-toggle");
    if (toggle) {
      toggle.addEventListener("click", function (event) {
        event.preventDefault();
        setLang(getLang() === "zh-CN" ? "en" : "zh-CN");
        var label = toggle.querySelector("[data-i18n]");
        if (label) {
          label.setAttribute("data-i18n", "lang.switch");
        }
        apply();
      });
    }
  });

  window.i18n = {
    t: t,
    apply: apply,
    getLang: getLang,
    setLang: setLang
  };
})();
