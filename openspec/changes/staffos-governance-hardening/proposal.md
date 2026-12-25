# Proposal: 治理加固（优化审查高优先级）

## Why

落实 Qoder 审查 S02/S03/S04/S09/S10 与 P02：XSS 转义、授予原子校验与岗位工具子集、每日预算、审计快照、检索预计算、可选 API Key 鉴权。

## What Changes

见 design.md 与 specs/。

## Impact

- Affected code: backend/app/, backend/tests/, frontend/index.html, README.md
- 治理层语义不弱化；永不授权集只增不减。
