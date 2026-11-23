-- ============================================================
-- ECN 影响雷达｜D2 业务表建表脚本（MySQL 8.0.33 / InnoDB / utf8mb4）
-- 业务表恰好 6 张；仅 DDL，无演示数据（演示数据由 backend/seed.py 负责）
-- 草案：Plan 子代理只读输出；主调度按 AGENTS.md 规则 9 落盘后执行
-- 口径：同目录 db_schema.md + requirements.md 第 9 节（本人 2026-11-12 拍板 12 问）
-- 执行（项目根目录下）：mysql -u root -p < .workbuddy/specs/db_schema.sql
-- ============================================================

-- 业务库：ecn_radar（本项目专用）。2026-11-13 已按本人拍板清理同名旧项目残留：
-- 旧库 12 张表（含 3 条 ECN / 21 条影响项）整体移入归档库 ecn_radar_archive 并双份备份，
-- 本库只保留 sys_user / ecn / impact_item / signoff / change_log / doc_index 这 6 张表。
CREATE DATABASE IF NOT EXISTS `ecn_radar`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `ecn_radar`;

-- 1 / 6：系统用户与角色（无外键，最先建）
CREATE TABLE IF NOT EXISTS `sys_user` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `username`      VARCHAR(64)  NOT NULL COMMENT '登录名（唯一）',
  `password_hash` VARCHAR(255) NOT NULL COMMENT '密码哈希（bcrypt，不存明文）',
  `role`          VARCHAR(32)  NOT NULL COMMENT '角色：ENGINEER 工艺员 / QUALITY 质量 / PURCHASE 采购 / WORKSHOP 车间 / ADMIN 管理员',
  `created_at`    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_sys_user_username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统用户与角色';

-- 2 / 6：ECN 主表（无外键，先于所有含 ecn_id 的子表）
CREATE TABLE IF NOT EXISTS `ecn` (
  `id`           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `ecn_no`       VARCHAR(64)  NOT NULL COMMENT 'ECN 编号（唯一）',
  `title`        VARCHAR(255) NOT NULL COMMENT '变更标题',
  `part_no`      VARCHAR(64)  NOT NULL COMMENT '零件号',
  `part_version` VARCHAR(32)  NOT NULL COMMENT '零件版本（与 part_no 联合索引）',
  `summary`      TEXT NULL COMMENT '变更摘要',
  `safety_flag`  TINYINT NOT NULL DEFAULT 0 COMMENT '是否安全件：0 否 / 1 是（安全件须质量部人工签）',
  `status`       VARCHAR(16) NOT NULL DEFAULT 'draft' COMMENT '状态：draft / pending / signed / logged / published',
  `created_by`   VARCHAR(64) NULL COMMENT '创建人（sys_user.username，工艺员录入）',
  `created_at`   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间（编制时长基线）',
  `updated_at`   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_ecn_ecn_no` (`ecn_no`),
  KEY `idx_ecn_part_no_version` (`part_no`, `part_version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='ECN 主表：一份工程变更一条记录';

-- 3 / 6：影响项与依据出处（FK -> ecn.id）
CREATE TABLE IF NOT EXISTS `impact_item` (
  `id`               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `ecn_id`           BIGINT UNSIGNED NOT NULL COMMENT '所属 ECN（ecn.id）',
  `object_type`      VARCHAR(32)  NOT NULL COMMENT '影响对象类型：BOM_NODE / WORK_INSTRUCTION / PROCESS_CARD / GAUGE_LIST（前两类必须列，D1 第 5 问 B）',
  `object_ref`       VARCHAR(255) NOT NULL COMMENT '影响对象引用（与 ecn_id 联合唯一，避免重复列项）',
  `evidence_file`    VARCHAR(255) NULL COMMENT '依据文件名（D1 第 1/6 问 A：文件名 + 页码即为有效依据）',
  `evidence_page`    VARCHAR(64)  NULL COMMENT '依据页码 / 位置，VARCHAR 兼容 P12-13、附件A 等写法',
  `evidence_bom_row` VARCHAR(128) NULL COMMENT '依据 BOM 行号，可选补充定位，不单独构成依据',
  `source`           VARCHAR(16)  NOT NULL DEFAULT 'agent' COMMENT '来源：agent 智能体生成 / manual 人工增删改',
  `status`           VARCHAR(16)  NOT NULL DEFAULT 'draft' COMMENT '状态：draft / confirmed / signed / rejected',
  `updated_by`       VARCHAR(64)  NULL COMMENT '最后修改人（sys_user.username）',
  `created_at`       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_impact_ecn_ref` (`ecn_id`, `object_ref`),
  KEY `idx_impact_ecn_status` (`ecn_id`, `status`),
  CONSTRAINT `fk_impact_ecn` FOREIGN KEY (`ecn_id`) REFERENCES `ecn` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='ECN 影响项与依据出处';

-- 4 / 6：会签留痕表（FK -> ecn.id；仅普通索引，绝不唯一）
CREATE TABLE IF NOT EXISTS `signoff` (
  `id`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键（每次会签动作一行）',
  `ecn_id`     BIGINT UNSIGNED NOT NULL COMMENT '所属 ECN（ecn.id）',
  `role`       VARCHAR(32)  NOT NULL COMMENT '会签角色：工艺 / 质量 / 采购 / 车间（与 sys_user.role 对应）',
  `approver`   VARCHAR(64)  NULL COMMENT '真实签字人（sys_user.username，仅本人可改，管理员不可代改，D1 第 4 问 A）',
  `opinion`    TEXT NULL COMMENT '会签意见 / 驳回理由',
  `status`     VARCHAR(16)  NOT NULL DEFAULT 'pending' COMMENT '会签状态：pending / approved / rejected',
  `signed_at`  DATETIME NULL COMMENT '签字时间（pending 时为空）',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本轮记录创建时间（区分多轮会签）',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_signoff_ecn_role` (`ecn_id`, `role`),
  CONSTRAINT `fk_signoff_ecn` FOREIGN KEY (`ecn_id`) REFERENCES `ecn` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='会签留痕表：独立状态历史表，支持同一 ECN 多轮驳回重签';

-- 5 / 6：变更台账与换版记录（FK -> ecn.id）
CREATE TABLE IF NOT EXISTS `change_log` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `ecn_id`            BIGINT UNSIGNED NOT NULL COMMENT '所属 ECN（ecn.id）',
  `action`            VARCHAR(64) NULL COMMENT '台账动作：登记台账 / 换版 / 提交会签 / 发布 等',
  `from_version`      VARCHAR(64) NULL COMMENT '变更前版本',
  `to_version`        VARCHAR(64) NULL COMMENT '变更后版本',
  `operator`          VARCHAR(64) NULL COMMENT '操作人（sys_user.username，工艺员）',
  `workshop_notified` TINYINT NOT NULL DEFAULT 0 COMMENT '是否已通知车间：0 否 / 1 是（发布须人工触发）',
  `published_at`      DATETIME NULL COMMENT '实际发布时间（logged 转 published 由人触发）',
  `created_at`        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '台账登记时间',
  PRIMARY KEY (`id`),
  CONSTRAINT `fk_change_log_ecn` FOREIGN KEY (`ecn_id`) REFERENCES `ecn` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='变更台账与换版记录';

-- 6 / 6：RAG 文档元数据索引（无外键，原文本体入 Chroma）
CREATE TABLE IF NOT EXISTS `doc_index` (
  `id`             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `doc_type`       VARCHAR(32)  NULL COMMENT '文档类型：BOM / WORK_INSTRUCTION / PROCESS_CARD / GAUGE_LIST 等',
  `file_name`      VARCHAR(255) NOT NULL COMMENT '原始文件名（依据出处的文件名）',
  `page_no`        VARCHAR(64)  NULL COMMENT '页码 / 位置，VARCHAR 兼容 P12-13、附件A 等写法',
  `part_no`        VARCHAR(64)  NOT NULL COMMENT '关联零件号',
  `doc_version`    VARCHAR(32)  NOT NULL COMMENT '文档版本（与 part_no 联合索引）',
  `chunk_id`       VARCHAR(128) NULL COMMENT 'Chroma 向量库 chunk 标识；原文入 Chroma，不存 MySQL',
  `has_text_layer` TINYINT NOT NULL DEFAULT 1 COMMENT '是否有文本层：0 无（进 OCR 队列）/ 1 有',
  `created_at`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '入库时间',
  PRIMARY KEY (`id`),
  KEY `idx_doc_part_version` (`part_no`, `doc_version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='RAG 文档元数据索引：仅存元数据，原文入 Chroma';
