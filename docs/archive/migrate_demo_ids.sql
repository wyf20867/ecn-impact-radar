-- 演示数据编号统一迁移：DEMO 风格 → 真实风格
-- 执行前先备份 ecn_radar 库；本脚本只含 UPDATE，无 DROP/ALTER/TRUNCATE
-- 对应replace_demo_ids.py 全项目文本替换，二者必须同批执行

-- 1) ecn 主表：编号、零件号
UPDATE ecn SET ecn_no='ECN-2026-0101', part_no='B1-CAL-4821' WHERE ecn_no='ECN-DEMO-001';
UPDATE ecn SET ecn_no='ECN-2026-0102', part_no='B1-DSK-2350' WHERE ecn_no='ECN-DEMO-002';
UPDATE ecn SET ecn_no='ECN-2026-0103', part_no='B1-CAP-4821' WHERE ecn_no='ECN-DEMO-003';
UPDATE ecn SET part_no='B1-CAL-4821' WHERE part_no='DEMO-PART-001';
UPDATE ecn SET part_no='B1-DSK-2350' WHERE part_no='DEMO-PART-002';
UPDATE ecn SET part_no='B1-CAP-4821' WHERE part_no='DEMO-PART-003';
UPDATE ecn SET title=REPLACE(title,'本地复现用-','') WHERE title LIKE '本地复现用-%';
UPDATE ecn SET summary=REPLACE(REPLACE(summary,'本地复现用模拟数据：',''),'本地复现用模拟数据','') WHERE summary LIKE '%本地复现用%';

-- 2) impact_item：影响对象引用 + 依据文件名（长串优先）
UPDATE impact_item SET object_ref=REPLACE(object_ref,'DEMO-PART-001','B1-CAL-4821') WHERE object_ref LIKE '%DEMO-PART%';
UPDATE impact_item SET object_ref=REPLACE(object_ref,'DEMO-PART-002','B1-DSK-2350') WHERE object_ref LIKE '%DEMO-PART%';
UPDATE impact_item SET object_ref=REPLACE(object_ref,'DEMO-PART-003','B1-CAP-4821') WHERE object_ref LIKE '%DEMO-PART%';
UPDATE impact_item SET object_ref='WI-B1-CAL-4821-A' WHERE object_ref='WI-DEMO-001';
UPDATE impact_item SET object_ref='WI-B1-DSK-2350-B' WHERE object_ref='WI-DEMO-002';
UPDATE impact_item SET object_ref='WI-B1-CAP-4821-A' WHERE object_ref='WI-DEMO-003';
UPDATE impact_item SET object_ref='PC-B1-CAL-4821-A' WHERE object_ref='PC-DEMO-001';
UPDATE impact_item SET evidence_file=REPLACE(evidence_file,'DEMO-PART-001','B1-CAL-4821') WHERE evidence_file LIKE '%DEMO%';
UPDATE impact_item SET evidence_file=REPLACE(evidence_file,'DEMO-PART-002','B1-DSK-2350') WHERE evidence_file LIKE '%DEMO%';
UPDATE impact_item SET evidence_file=REPLACE(evidence_file,'DEMO-PART-003','B1-CAP-4821') WHERE evidence_file LIKE '%DEMO%';

-- 3) doc_index：依据文档元数据（file_name / part_no）
UPDATE doc_index SET file_name=REPLACE(file_name,'DEMO-PART-001','B1-CAL-4821') WHERE file_name LIKE '%DEMO%';
UPDATE doc_index SET file_name=REPLACE(file_name,'DEMO-PART-002','B1-DSK-2350') WHERE file_name LIKE '%DEMO%';
UPDATE doc_index SET file_name=REPLACE(file_name,'DEMO-PART-003','B1-CAP-4821') WHERE file_name LIKE '%DEMO%';
UPDATE doc_index SET part_no='B1-CAL-4821' WHERE part_no='DEMO-PART-001';
UPDATE doc_index SET part_no='B1-DSK-2350' WHERE part_no='DEMO-PART-002';
UPDATE doc_index SET part_no='B1-CAP-4821' WHERE part_no='DEMO-PART-003';
