# extensibility 规格

## Requirement: 七类插件统一注册与解析
系统 SHALL 以统一清单登记 kernel/context/memory/tool/skill/model/eval
七类插件，每类至少一个已启用内置兜底，resolve 返回当前生效插件。

### Scenario: 内置种子覆盖七类
- WHEN 查询注册表统计
- THEN 七类均有已启用插件且 resolve 非空；外部内核为 planned 且停用

## Requirement: 第三方审核红线
系统 MUST 拒绝申请永不授权工具、声明禁止能力、通配权限、
缺分类强制声明、许可证不在白名单或危险入口的第三方插件；
作者 MUST NOT 自审，未审核通过 MUST NOT 启用。

### Scenario: 红线插件登记被拒
- WHEN 第三方插件申请 refund_execute
- THEN 登记返回 400 且不进注册表

## Requirement: 热插拔与版本兼容
启停 SHALL 立即改变 resolve 结果并留审计；core 插件 MUST NOT 停用；
版本不兼容插件可登记但 MUST NOT 启用。

### Scenario: 启用第三方记忆插件
- WHEN 审核通过并启用高优先级第三方记忆插件
- THEN resolve(memory) 切换到该插件，停用后回内置兜底
