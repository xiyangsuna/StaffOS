# 严格版本化规范

## 规则
1. 语义化版本 SemVer：`MAJOR.MINOR.PATCH`。MAJOR=不兼容变更，MINOR=新功能，PATCH=修复/优化。
2. 唯一版本源：根目录 `VERSION` 文件；后端 `/api/health`、README、CHANGELOG 必须一致，CI 校验。
3. 每版必备：CHANGELOG 条目（依据+实测数字）、开发日志、OpenSpec 变更归档、测试全绿、Git 标签 `vX.Y.Z`。
4. 未发布改动只进 CHANGELOG「未发布」区，不提前改 VERSION。
5. 破坏性变更必须写迁移说明与回滚预案，MAJOR 才允许。
6. 员工版本（培训升级 v1.1 等）与平台版本分开计数，互不混用。
7. 依赖版本锁定：requirements 写明版本范围，升级走单独变更并跑回归。

## 已发布
| 版本 | 内容 | 依据 | 测试 |
|---|---|---|---|
| v0.1.0 | 客服员工闭环 | 蓝图一期 | 6 passed，考试19/20 |
| v0.2.0 | 销售助理+Vibe规则+CI+LLM适配 | 雇主要求 | 11 passed，客服20/20 |
| v0.3.0 | 七岗全部+治理加固+培训计费 | 雇主「全部开发完」 | 15 passed |
| v0.4.0 | Qoder优化5项+手搓内核+选型定版 | 审查条目+内核调研 | 45 passed |
