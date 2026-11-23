<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">影响项核对</h1>
        <p class="page-desc">
          逐条核对影响清单：<b>每条必须能回链到文件 + 页码</b>，BOM 行号只作补充定位。
          漏列不可接受、误列可以接受，确认点在提交会签之前。
        </p>
      </div>
      <div class="page-actions">
        <el-button v-if="canWrite" :icon="Plus" @click="openCreate">新增影响项</el-button>
        <el-button v-if="canSubmit" type="primary" :icon="Promotion" @click="onSubmitForSign">提交会签</el-button>
      </div>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-select v-model="selectedId" placeholder="请选择 ECN" filterable style="width: 380px" @change="onEcnChange">
          <el-option v-for="e in ecnOptions" :key="e.id"
            :label="`${e.ecn_no} | ${e.part_no ?? ''} | ${statusLabel(e.status)}`" :value="e.id" />
        </el-select>
        <template v-if="currentEcn">
          <el-tag :type="statusTagType(currentEcn.status)" size="small">{{ statusLabel(currentEcn.status) }}</el-tag>
          <el-tag v-if="currentEcn.safety_flag === 1" type="danger" size="small">安全件</el-tag>
        </template>
        <span class="toolbar-spacer" />
      </div>

      <!-- ECN 要点：键值列表，长编号与摘要都不会把标签挤成竖排 -->
      <div v-if="currentEcn" class="panel ecn-panel">
        <div class="kv">
          <span class="kv-k">ECN 编号</span>
          <span class="kv-v is-mono is-ellipsis" :title="currentEcn.ecn_no">{{ currentEcn.ecn_no }}</span>
        </div>
        <div class="kv">
          <span class="kv-k">零件号 / 版本</span>
          <span class="kv-v">
            {{ currentEcn.part_no }}<template v-if="currentEcn.part_version"> <span class="muted">/</span> {{ currentEcn.part_version }}</template>
          </span>
        </div>
        <div class="kv">
          <span class="kv-k">标题</span>
          <span class="kv-v">{{ currentEcn.title || '—' }}</span>
        </div>
        <div class="kv">
          <span class="kv-k">变更摘要</span>
          <span class="kv-v is-dim">{{ currentEcn.summary || '—' }}</span>
        </div>
      </div>

      <el-table :data="items" v-loading="loading" class="items-table">
        <el-table-column label="对象类型" width="136">
          <template #default="{ row }">
            <span class="obj-type" :class="'is-' + row.object_type.toLowerCase()">
              {{ objectTypeLabel(row.object_type) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="object_ref" label="影响对象" min-width="160" show-overflow-tooltip>
          <template #default="{ row }"><span class="mono obj-ref">{{ row.object_ref }}</span></template>
        </el-table-column>
        <el-table-column prop="evidence_file" label="依据文件" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.evidence_file" class="mono">{{ row.evidence_file }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column prop="evidence_page" label="页码" width="88">
          <template #default="{ row }">
            <span v-if="row.evidence_page" class="mono">{{ row.evidence_page }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column v-if="!compact" prop="evidence_bom_row" label="BOM 行号" width="120" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.evidence_bom_row" class="mono muted">{{ row.evidence_bom_row }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column v-if="!compact" prop="source" label="来源" width="88">
          <template #default="{ row }"><span class="src-text">{{ row.source === 'agent' ? '智能体' : '人工' }}</span></template>
        </el-table-column>
        <el-table-column label="状态" width="94">
          <template #default="{ row }">
            <el-tag :type="itemTagType(row.status)" size="small">{{ itemStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="canWrite ? 180 : 116" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button link type="primary" @click="openDrawer(row)">查看依据</el-button>
              <span v-if="canWrite" class="sep" />
              <el-button v-if="canWrite" link @click="openEdit(row)">编辑</el-button>
              <el-button v-if="canWrite" link type="danger" @click="onDelete(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty-state">
            <span class="es-icon"><el-icon><Aim /></el-icon></span>
            <div class="es-text">
              {{ currentEcn ? '该 ECN 暂无影响项，点击右上角「新增影响项」开始核对。' : '请先选择一份 ECN。' }}
            </div>
          </div>
        </template>
      </el-table>
      <div class="pager">
        <el-pagination background layout="total, prev, pager, next"
          :total="itemTotal" v-model:current-page="itemPage" :page-size="itemPageSize" @current-change="fetchItems" />
      </div>
    </div>

    <!-- 增删改弹窗：表单校验强制 object_type / object_ref / evidence_file / evidence_page -->
    <el-dialog v-model="dialogVisible" :title="editingId === null ? '新增影响项' : '编辑影响项'" width="560px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-position="top">
        <el-form-item label="对象类型" prop="object_type">
          <el-select v-model="formData.object_type" placeholder="选择对象类型" style="width: 100%" @change="onObjectTypeChange">
            <el-option v-for="o in OBJECT_TYPE_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <div class="type-guide">{{ typeGuide.hint }}</div>
        </el-form-item>
        <el-form-item label="影响对象" prop="object_ref">
          <el-select
            v-model="formData.object_ref" filterable allow-create default-first-option
            :placeholder="typeGuide.ref" style="width: 100%" @change="onObjectRefChange"
          >
            <el-option v-for="o in objectCandidates" :key="o.ref" :label="o.value" :value="o.ref">
              <span>{{ o.value }}</span>
              <span v-if="o.value !== o.ref" class="obj-ref">（{{ o.ref }}）</span>
            </el-option>
          </el-select>
          <div class="field-hint">
            点开下拉即可选候选，也可输入关键字筛选或直接手输。
            <template v-if="formData.object_type === 'BOM_NODE'">
              BOM 节点候选来自只读 PLM 快照<span v-if="!objectCandidates.length">；当前未加载到候选，可直接输入零件号</span>。
            </template>
            <template v-else>候选来自已登记的依据文件。</template>
          </div>
        </el-form-item>
        <div class="grid grid-2 form-row">
          <el-form-item label="依据文件" prop="evidence_file">
            <el-autocomplete v-model="formData.evidence_file" :fetch-suggestions="queryDocFiles" :placeholder="typeGuide.evidence" clearable style="width: 100%" @select="onDocFileSelect" />
          </el-form-item>
          <el-form-item label="依据页码" prop="evidence_page">
            <el-input v-model="formData.evidence_page" placeholder="选依据文件后自动带出，可改" />
          </el-form-item>
        </div>
        <div class="grid grid-2 form-row">
          <el-form-item label="BOM 行号（补充定位）" prop="evidence_bom_row">
            <el-select
              v-model="formData.evidence_bom_row" placeholder="可手填，如 BOM_ROW_19" clearable
              filterable allow-create style="width: 100%"
              :disabled="formData.object_type !== 'BOM_NODE'"
            >
              <el-option v-for="r in bomRowOptions" :key="r.value" :label="r.label" :value="r.value" />
            </el-select>
            <div class="field-hint">
              {{ formData.object_type === 'BOM_NODE'
                ? '只读 PLM 快照的行号，选 BOM 对象后自动带出；它不是依据，文件名+页码才是。'
                : '仅 BOM 节点适用；当前对象类型不需要 BOM 行号。' }}
            </div>
          </el-form-item>
          <el-form-item label="来源">
            <el-select v-model="formData.source" style="width: 100%">
              <el-option label="人工添加" value="manual" />
              <el-option label="智能体建议" value="agent" />
            </el-select>
            <div class="field-hint">只记录最初由谁提出：智能体建议＝BOM/RAG 召回，人工添加＝手动录入；两者都必须人工确认后才进待签清单。</div>
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 依据回链抽屉：原有回链流程 + 检索策略实验 + 辅助问答（页签，不新增页面） -->
    <el-drawer v-model="drawerVisible" title="依据回链 · 本地复现用模拟数据" size="58%" @open="onDrawerOpen" @close="onDrawerClose">
      <template v-if="currentRow">
        <el-tabs v-model="drawerTab" class="rag-tabs" @tab-change="onDrawerTabChange">
          <el-tab-pane label="依据回链" name="evidence">
        <div class="panel drawer-panel">
          <div class="section-title">
            当前影响项
            <small>右列即「有效依据」</small>
          </div>
          <div class="meta-grid drawer-meta">
            <div class="meta-item">
              <div class="meta-label">影响对象</div>
              <div class="meta-value is-mono">{{ currentRow.object_ref }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">对象类型</div>
              <div class="meta-value">{{ objectTypeLabel(currentRow.object_type) }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">依据文件</div>
              <div class="meta-value is-mono" :class="{ 'is-dim': !currentRow.evidence_file }">{{ currentRow.evidence_file || '（空）' }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">页码</div>
              <div class="meta-value is-mono" :class="{ 'is-dim': !currentRow.evidence_page }">{{ currentRow.evidence_page || '（空）' }}</div>
            </div>
          </div>
        </div>

        <div class="toolbar drawer-toolbar">
          <el-input v-model="q" style="width: 300px" placeholder="文件名 / 对象号 / 零件号" @keyup.enter="runSearch">
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
          <el-button type="primary" :loading="searching" @click="runSearch">检索</el-button>
          <span v-if="widened" class="toolbar-note">已按零件号兜底检索（召回优先）</span>
        </div>

        <div class="card hit-card" v-if="hits.length">
          <el-table :data="hits" size="small" highlight-current-row @row-click="onHitClick">
            <el-table-column label="依据标题" min-width="230" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="hit-title">{{ row.title || row.file_name }}</div>
                <div class="hit-file mono">{{ row.file_name }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="page" label="页码" width="76" />
            <el-table-column prop="doc_version" label="版本" width="84" />
            <el-table-column prop="score" label="相关度" width="92">
              <template #default="{ row }"><span class="score">{{ Number(row.score).toFixed(3) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="100">
              <template #default="{ row }">
                <el-button size="small" type="primary" link @click.stop="onPreview(row)">查看原文</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
        <div v-else class="empty-state hit-empty">
          <span class="es-icon"><el-icon><Search /></el-icon></span>
          <div class="es-text">无命中，或依据出处未在 doc_index 登记。可人工核对后用命中结果回填。</div>
        </div>

        <div v-if="preview" class="card preview-card">
          <div class="section-title">
            该页原文
            <small>{{ preview.pdf_url ? 'PDF 可打开' : '仅文本' }}</small>
          </div>
          <div class="meta-grid preview-meta">
            <div class="meta-item">
              <div class="meta-label">文件</div>
              <div class="meta-value is-mono">{{ preview.file_name }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">页码</div>
              <div class="meta-value">{{ preview.page }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">文档类型</div>
              <div class="meta-value">{{ preview.doc_type || '—' }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">零件号 / 版本</div>
              <div class="meta-value">{{ preview.part_no || '—' }} / {{ preview.doc_version || '—' }}</div>
            </div>
          </div>
          <pre class="preview-text mono">{{ preview.text }}</pre>
          <div class="preview-foot">
            <el-button type="primary" plain @click="pdfOpen = true">
              查看原文
            </el-button>
            <span v-if="backfillHint" class="tip lock-hint">{{ backfillHint }}</span>
            <el-button
              type="success" :icon="Check" :loading="backfilling"
              :disabled="!selectedHit || !canWrite" :title="backfillHint"
              @click="backfill"
            >
              用该命中回填依据
            </el-button>
          </div>
        </div>
          </el-tab-pane>

          <!-- 页签②：RAG 检索策略 + A/B 对比 + 切块预览（辅助实验，不改变清单） -->
          <el-tab-pane label="检索策略与实验" name="strategy">
            <div class="panel">
              <div class="section-title">
                RAG 检索策略
                <small>进程内生效，重启后按环境配置恢复</small>
              </div>
              <div class="meta-grid" style="margin-bottom: 12px">
                <div class="meta-item is-wide">
                  <div class="meta-label">当前启用</div>
                  <div class="meta-value">
                    <span v-if="strategies.enabled?.length" class="tag-group">
                      <span v-for="id in strategies.enabled" :key="id" class="chip"><span class="dot success" />{{ strategyLabel(id) }}</span>
                    </span>
                    <span v-else class="muted">未启用任何策略（基线检索）</span>
                  </div>
                </div>
              </div>
              <template v-if="isAdmin">
                <el-checkbox-group v-model="strategyEnabled" class="strategy-checks">
                  <el-checkbox v-for="s in strategies.available" :key="s.id" :value="s.id">
                    <span class="st-name">{{ s.label }}</span>
                    <span class="st-desc">{{ s.desc }}</span>
                  </el-checkbox>
                </el-checkbox-group>
                <div class="strategy-foot">
                  <el-button type="primary" size="small" :loading="strategySaving" @click="saveStrategies">保存策略</el-button>
                  <span class="tip">{{ strategyMessage || '勾选后点保存；切换会影响后续 A/B 对比的「开启」一侧。' }}</span>
                </div>
              </template>
              <div v-else class="strategy-readonly">
                <div v-for="s in strategies.available" :key="s.id" class="strategy-row">
                  <el-tag size="small" :type="strategies.enabled?.includes(s.id) ? 'success' : 'info'">
                    {{ strategies.enabled?.includes(s.id) ? '已启用' : '未启用' }}
                  </el-tag>
                  <span class="st-name">{{ s.label }}</span>
                  <span class="st-desc">{{ s.desc }}</span>
                </div>
                <div class="tip">策略切换仅管理员可操作，此处只读展示。</div>
              </div>
              <div v-if="strategies.modules?.length" class="module-line">
                <span class="meta-label">管线模块：</span>
                <span v-for="m in strategies.modules" :key="m.id" class="chip">
                  <span class="dot" :class="m.enabled ? 'success' : 'info'" />{{ m.label }}
                </span>
              </div>
            </div>

            <div class="panel">
              <div class="section-title">
                同题 A/B 对比
                <small>同一 query 关闭 / 开启策略各检索一次</small>
              </div>
              <div class="toolbar ab-toolbar">
                <el-input v-model="abQuery" style="width: 280px" placeholder="输入检索问题，如：密封圈扭矩" @keyup.enter="runAb">
                  <template #prefix><el-icon><Search /></el-icon></template>
                </el-input>
                <span class="tip">条数</span>
                <el-input-number v-model="abTopK" :min="1" :max="30" size="small" controls-position="right" style="width: 104px" />
                <el-button type="primary" :loading="abLoading" @click="runAb">开始对比</el-button>
              </div>
              <div v-if="abResult" class="ab-result">
                <div class="ab-delta" :class="abDeltaClass">{{ abDeltaText }}</div>
                <div class="grid grid-2 ab-cols">
                  <div class="ab-col ab-before">
                    <div class="ab-col-head">
                      <span class="ab-badge is-off">关</span>
                      <b>基线（关闭策略）</b>
                      <span class="ab-count">{{ abResult.before.returned }} 条</span>
                    </div>
                    <div class="ab-answer">
                      <div class="ab-answer-label">回答（engineer 模板按本侧依据拼装）</div>
                      <div class="ab-answer-text">{{ abResult.before.answer || '—' }}</div>
                    </div>
                    <div v-if="abResult.before.items?.length" class="ab-list">
                      <div v-for="(it, i) in abResult.before.items" :key="'b' + i" class="ab-item">
                        <div class="ab-item-title">{{ it.title || it.file_name }}</div>
                        <div class="ab-item-meta mono">{{ it.file_name }} · 第 {{ it.page }} 页 · <span class="score">{{ Number(it.score).toFixed(3) }}</span></div>
                      </div>
                    </div>
                    <div v-else class="ab-empty">无命中</div>
                  </div>
                  <div class="ab-col ab-after">
                    <div class="ab-col-head">
                      <span class="ab-badge is-on">开</span>
                      <b>启用策略</b>
                      <span class="ab-count">{{ abResult.after.returned }} 条</span>
                    </div>
                    <div class="ab-answer">
                      <div class="ab-answer-label">回答（engineer 模板按本侧依据拼装）</div>
                      <div class="ab-answer-text">{{ abResult.after.answer || '—' }}</div>
                    </div>
                    <div v-if="abResult.after.items?.length" class="ab-list">
                      <div v-for="(it, i) in abResult.after.items" :key="'a' + i" class="ab-item">
                        <div class="ab-item-title">
                          {{ it.title || it.file_name }}
                          <el-tag v-if="isNewAfter(it)" size="small" type="success" effect="light">新增</el-tag>
                        </div>
                        <div class="ab-item-meta mono">{{ it.file_name }} · 第 {{ it.page }} 页 · <span class="score">{{ Number(it.score).toFixed(3) }}</span></div>
                      </div>
                    </div>
                    <div v-else class="ab-empty">无命中</div>
                  </div>
                </div>
                <div class="preview-note">{{ abResult.note }}</div>
              </div>
              <div v-else class="empty">输入问题并点击「开始对比」，查看策略开关对召回的影响。</div>
            </div>

            <div class="panel">
              <div class="section-title">
                切块预览
                <small>只读预览，不写库 / 不写索引；每块保留原页码</small>
              </div>
              <div class="toolbar ab-toolbar">
                <el-select v-model="chunkFile" filterable allow-create placeholder="选择或输入语料文件" style="width: 280px">
                  <el-option v-for="f in docFileNames" :key="f" :label="f" :value="f" />
                </el-select>
                <span class="tip">块大小</span>
                <el-input-number v-model="chunkSize" :min="0" :step="100" size="small" controls-position="right" style="width: 104px" />
                <span class="tip">重叠</span>
                <el-input-number v-model="chunkOverlap" :min="0" :step="20" size="small" controls-position="right" style="width: 96px" />
                <el-button type="primary" :loading="chunkLoading" @click="runChunkPreview">预览切块</el-button>
              </div>
              <div v-if="chunkResult" class="chunk-result">
                <div class="preview-summary">
                  <span>文件：<b class="mono">{{ chunkResult.file_name }}</b></span>
                  <span>切块数：<b>{{ chunkResult.chunks?.length ?? 0 }}</b></span>
                  <span>块大小：<b>{{ chunkResult.chunk_size }}</b></span>
                  <span>重叠：<b>{{ chunkResult.overlap }}</b></span>
                </div>
                <el-table :data="chunkResult.chunks || []" size="small" max-height="260" style="margin-top: 10px">
                  <el-table-column prop="idx" label="块号" width="64" />
                  <el-table-column prop="page" label="页码" width="72" />
                  <el-table-column prop="text_len" label="长度" width="80" />
                  <el-table-column prop="preview" label="预览文本" min-width="260" show-overflow-tooltip />
                </el-table>
                <div class="preview-note">{{ chunkResult.note }}</div>
              </div>
              <div v-else class="empty">选择语料文件后点击「预览切块」。</div>
            </div>

            <div class="panel">
              <div class="section-title">
                文档上传解析预览
                <small>仅解析预览，不写库 / 不写索引</small>
              </div>
              <div class="toolbar upload-toolbar">
                <el-upload
                  :auto-upload="false"
                  :show-file-list="false"
                  :limit="1"
                  accept=".txt,.md,.json"
                  :before-upload="beforeUpload"
                  :on-change="onUploadChange"
                >
                  <el-button size="small">选择文件</el-button>
                </el-upload>
                <span class="upload-file-name mono">
                  {{ pendingFile?.name || '未选择文件（仅支持 .txt / .md / .json，≤2MB）' }}
                </span>
                <el-button size="small" type="primary" :loading="uploading" :disabled="!pendingFile" @click="doUpload">
                  上传并预览
                </el-button>
              </div>
              <div v-if="uploadResult" class="upload-result">
                <div class="meta-grid upload-meta">
                  <div class="meta-item">
                    <div class="meta-label">文件名</div>
                    <div class="meta-value is-mono">{{ uploadResult.file_name }}</div>
                  </div>
                  <div class="meta-item">
                    <div class="meta-label">大小</div>
                    <div class="meta-value">{{ formatSize(uploadResult.size_bytes) }}</div>
                  </div>
                  <div class="meta-item">
                    <div class="meta-label">文档类型</div>
                    <div class="meta-value">{{ uploadResult.doc_type }}</div>
                  </div>
                  <div class="meta-item">
                    <div class="meta-label">页数</div>
                    <div class="meta-value">{{ uploadResult.pages?.length ?? 0 }} 页</div>
                  </div>
                  <div class="meta-item is-wide">
                    <div class="meta-label">支持格式</div>
                    <div class="meta-value">{{ uploadResult.supported_formats?.join(' / ') }}</div>
                  </div>
                </div>
                <div class="upload-preview-title">解析预览（前若干字）</div>
                <pre class="upload-preview mono">{{ uploadResult.preview }}</pre>
                <div v-if="uploadResult.pages?.length" class="upload-pages">
                  <div v-for="(p, pi) in uploadResult.pages" :key="pi" class="upload-page">
                    <span class="upload-page-no mono">第 {{ p.page }} 页</span>
                    <span class="upload-page-text">{{ p.text.slice(0, 120) }}</span>
                  </div>
                </div>
                <div class="soft-alert warning upload-warning">
                  <span class="sa-ico">!</span>
                  <span>仅解析预览，未入库；入库需管理员操作。{{ uploadResult.note }}</span>
                </div>
              </div>
              <div v-else class="empty">选择 .txt / .md / .json 文件（≤2MB）后点击「上传并预览」。</div>
            </div>
          </el-tab-pane>

          <!-- 页签③：多轮追问辅助区（不改变影响项清单） -->
          <el-tab-pane label="辅助问答" name="chat">
            <div class="soft-alert info">
              <span class="sa-ico">i</span>
              <span>
                辅助问答，不改变影响项清单。回答只由本次检索到的依据拼装；
                回填依据仍由「依据回链」页签中的「查看原文 → 用该命中回填依据」完成。
                可切换流式逐字输出、自定义模板，并用「双模板对比」并列查看两种模板的回答。
              </span>
            </div>
            <div class="chat-wrap">
              <div ref="chatScrollRef" class="chat-log">
                <div v-if="!chatMessages.length" class="empty">输入问题开始追问，例如：该零件的扭矩要求在哪个文件第几页？</div>
                <div v-for="(m, i) in chatMessages" :key="i" class="chat-msg" :class="'is-' + m.role">
                  <div class="chat-role">{{ m.role === 'user' ? '我' : '辅助问答' }}</div>
                  <div class="chat-bubble">
                    <div
                      class="chat-text"
                      :class="{ 'is-streaming': chatStreamMode && chatSending && m.role === 'assistant' && i === chatMessages.length - 1 }"
                    >{{ m.content }}</div>
                    <template v-if="m.role === 'assistant' && m.citations?.length">
                      <div class="chat-citations">
                        <div class="cit-head">依据出处（{{ m.citations.length }} 条，点击查看原文）</div>
                        <button v-for="(c, ci) in m.citations" :key="ci" class="cit-item" @click="previewCitation(c)">
                          <span class="cit-idx">[{{ ci + 1 }}]</span>
                          <span class="cit-title">{{ c.title }}</span>
                          <span class="cit-src mono">{{ c.file_name }} · 第 {{ c.page }} 页</span>
                          <span class="cit-open">查看 →</span>
                        </button>
                      </div>
                    </template>
                  </div>
                </div>
              </div>
              <div class="chat-compose">
                <div class="chat-tools">
                  <span class="preview-ctrl-label">提示词模板</span>
                  <el-select v-model="chatTemplate" size="small" style="width: 130px">
                    <el-option label="工程模式" value="engineer" />
                    <el-option label="审计模式" value="audit" />
                    <el-option label="自定义模板" value="custom" />
                  </el-select>
                  <el-button link size="small" type="primary" :loading="compareLoading" @click="runChatCompare">双模板对比</el-button>
                  <el-button link size="small" @click="chatMessages = []">清空对话</el-button>
                  <span class="toolbar-spacer" />
                  <span class="preview-ctrl-label">流式</span>
                  <el-switch v-model="chatStreamMode" size="small" :disabled="chatSending" />
                </div>
                <div v-if="chatTemplate === 'custom'" class="custom-template">
                  <div class="custom-template-label">自定义模板正文（留空回退工程模式；随 chat / chat-stream / chat-compare 一同发送）</div>
                  <el-input v-model="chatTemplateText" type="textarea" :rows="3"
                    placeholder="可使用 {query} 代表本轮问题、{citations} 代表已检索依据，例如：请依据 {citations} 回答 {query}" />
                </div>
                <el-input v-model="chatInput" type="textarea" :rows="2" :disabled="chatSending"
                  placeholder="输入问题，按 Enter 发送（Shift + Enter 换行）"
                  @keydown.enter.exact.prevent="sendChat" />
                <div class="chat-compose-foot">
                  <span class="tip">历史问题随请求发送，可连续追问{{ chatStreamMode ? '；流式逐字输出，可随时取消' : '' }}</span>
                  <el-button v-if="chatSending && chatStreamMode" size="small" @click="cancelChatStream">取消生成</el-button>
                  <el-button type="primary" size="small" :loading="chatSending" :disabled="!chatInput.trim()" @click="sendChat">发送</el-button>
                </div>
              </div>
            </div>

            <div class="panel compare-panel">
              <div class="section-title">
                双模板并列对比
                <small>同一问题只检索一次，两模板共用同一批依据</small>
              </div>
              <div class="compare-query-hint">{{ compareQueryHint }}</div>
              <div v-if="compareResult" class="compare-result">
                <div class="compare-note" :class="compareResult.same_citations ? 'is-same' : 'is-diff'">
                  {{ compareResult.same_citations ? '两侧引用依据完全相同' : '两侧引用依据存在差异' }}
                  <span class="compare-note-q">· 问题：{{ compareResult.query }}</span>
                </div>
                <div class="grid grid-2 compare-cols">
                  <div class="compare-col">
                    <div class="compare-col-head">
                      <span class="ab-badge is-on">工程</span>
                      <b>工程模式{{ chatTemplate === 'custom' && chatTemplateText.trim() ? '（自定义）' : '' }}</b>
                    </div>
                    <div class="compare-answer">{{ compareResult.engineer.answer }}</div>
                    <div class="chat-citations">
                      <div class="cit-head">依据出处（{{ compareResult.engineer.citations?.length ?? 0 }} 条）</div>
                      <button v-for="(c, ci) in compareResult.engineer.citations" :key="'ec' + ci" class="cit-item" @click="previewCitation(c)">
                        <span class="cit-idx">[{{ ci + 1 }}]</span>
                        <span class="cit-title">{{ c.title }}</span>
                        <span class="cit-src mono">{{ c.file_name }} · 第 {{ c.page }} 页</span>
                        <span class="cit-open">查看 →</span>
                      </button>
                    </div>
                  </div>
                  <div class="compare-col">
                    <div class="compare-col-head">
                      <span class="ab-badge is-off">审计</span>
                      <b>审计模式</b>
                    </div>
                    <div class="compare-answer">{{ compareResult.audit.answer }}</div>
                    <div class="chat-citations">
                      <div class="cit-head">依据出处（{{ compareResult.audit.citations?.length ?? 0 }} 条）</div>
                      <button v-for="(c, ci) in compareResult.audit.citations" :key="'ac' + ci" class="cit-item" @click="previewCitation(c)">
                        <span class="cit-idx">[{{ ci + 1 }}]</span>
                        <span class="cit-title">{{ c.title }}</span>
                        <span class="cit-src mono">{{ c.file_name }} · 第 {{ c.page }} 页</span>
                        <span class="cit-open">查看 →</span>
                      </button>
                    </div>
                  </div>
                </div>
                <div class="preview-note">{{ compareResult.note }}</div>
              </div>
              <div v-else class="empty">在上方输入问题后点击「双模板对比」，查看两种模板的回答与依据差异。</div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </template>
    </el-drawer>

    <el-dialog
      v-model="pdfOpen" title="依据原文" width="72%" top="3vh"
      class="pdf-dialog" destroy-on-close @closed="clearPdf"
    >
      <div v-if="preview" class="pdf-dialog-meta">
        <span>{{ preview.title }} · {{ preview.page }}</span>
        <span v-if="preview.pdf_page">定位第 {{ preview.pdf_page }} 页</span>
        <el-tag size="small" :type="preview.pdf_kind === '真实公开案例' ? 'success' : 'info'">
          {{ preview.pdf_kind }}
        </el-tag>
        <a
          v-if="preview.pdf_source_url" :href="preview.pdf_source_url"
          target="_blank" rel="noopener" class="pdf-source-link"
        >查看来源</a>
      </div>
      <!-- 应用内原文视图：不用浏览器 PDF 插件，避免内置朗读条在离线环境卡死且无法退出 -->
      <div v-if="preview" class="doc-viewer">
        <div class="doc-viewer-head">
          <span class="doc-viewer-file">{{ preview.file_name }}</span>
          <span class="doc-viewer-page">原文 · {{ preview.page }}</span>
        </div>
        <div class="doc-viewer-body">
          <p class="doc-para">{{ preview.text }}</p>
        </div>
        <div class="doc-viewer-foot">
          <span class="tip">本地复现原文由固定语料生成，非甲方真实工艺文件</span>
          <el-button
            v-if="preview.pdf_url" size="small" plain :loading="pdfLoading"
            @click="openPdfInNewTab"
          >在新标签打开 PDF</el-button>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Aim, Check, Plus, Promotion, Search } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { logAction } from '@/stores/userAudit'
import { useCompact } from '@/composables/useCompact'
import {
  statusLabel, statusTagType, objectTypeLabel, itemStatusLabel, OBJECT_TYPE_OPTIONS,
  type TagType,
} from '@/labels'
import type {
  AbCompareData, AbHit, ChatCitation, ChatCompareData, ChatData, ChatMessage, ChatTemplate,
  ChunksPreviewData, DocHit, DocPreviewData, Ecn, ImpactItem, ImpactItemCreatePayload,
  ImpactItemUpdatePayload, StrategiesData, UploadResult,
} from '@/types'

const route = useRoute()
// 窄屏隐藏「BOM 行号 / 来源」两列，避免固定操作列遮挡相邻列
const { compact } = useCompact()
const ecnOptions = ref<Ecn[]>([])
const selectedId = ref<number | null>(null)
const currentEcn = computed<Ecn | null>(() => ecnOptions.value.find((e) => e.id === selectedId.value) ?? null)

const items = ref<ImpactItem[]>([])
const itemTotal = ref(0)
const itemPage = ref(1)
const itemPageSize = 10 // 每页固定 10 条，超过则分页
const loading = ref(false)

const isEngineer = computed(() => authState.user?.role === 'ENGINEER')
// 检索策略切换仅管理员可操作（与 UsersView 角色判断口径一致），其余角色只读
const isAdmin = computed(() => authState.user?.role === 'ADMIN')
// 增删改与回填只在「草稿 + 工艺员」开放（后端 impact_items._assert_editable 同样约束）
const canWrite = computed(() => isEngineer.value && currentEcn.value?.status === 'draft')
const canSubmit = computed(() => isEngineer.value && currentEcn.value?.status === 'draft')
// 回填按钮禁用时给出具体原因，避免用户误以为「命中」点不动。
const backfillHint = computed(() => {
  if (!selectedHit.value) return '请先选择一条检索命中'
  if (!isEngineer.value) return '仅工艺员可回填依据'
  const status = currentEcn.value?.status
  if (status && status !== 'draft') {
    return `当前为「${statusLabel(status)}」，影响项已锁定；需撤回提交回到草稿后才能回填`
  }
  return ''
})

// 影响项状态标签色（与会签语义一致：已确认=绿，已驳回=红）
function itemTagType(status: string): TagType {
  if (status === 'confirmed' || status === 'signed') return 'success'
  if (status === 'rejected') return 'danger'
  return 'info'
}

async function loadEcnOptions(): Promise<void> {
  try {
    const data = await api.listEcn({ page: 1, page_size: 100 })
    ecnOptions.value = data.items
    // 承接路由参数 /impact?ecn_id=xx（从 ECN 录入页「进入核对」跳转）
    const fromQuery = Number(route.query.ecn_id)
    if (fromQuery && data.items.some((e) => e.id === fromQuery)) {
      selectedId.value = fromQuery
    } else if (selectedId.value === null && data.items.length) {
      selectedId.value = data.items[0].id
    }
    if (selectedId.value !== null) await fetchItems()
  } catch {
    // 统一错误提示
  }
}
async function fetchItems(): Promise<void> {
  if (selectedId.value === null) {
    items.value = []
    itemTotal.value = 0
    return
  }
  loading.value = true
  try {
    const data = await api.listItems({ ecn_id: selectedId.value, page: itemPage.value, page_size: itemPageSize })
    items.value = data.items
    itemTotal.value = data.total
  } catch {
    // 统一错误提示
  } finally {
    loading.value = false
  }
}
function onEcnChange(): void {
  itemPage.value = 1
  void fetchItems()
}
// ---- 表单辅助候选：已登记依据文件（含页码）、BOM 只读快照行号 ----
interface DocCandidate { value: string; file: string; page: string }
interface ObjectCandidate { value: string; ref: string; rows?: number[] }
const docFileCandidates = ref<DocCandidate[]>([])
async function loadDocCandidates(): Promise<void> {
  try {
    const data = await api.docCandidates()
    docFileCandidates.value = data.items.map((i) => ({
      value: i.title || i.file_name, file: i.file_name, page: i.page,
    }))
  } catch {
    // 候选加载失败不阻断手填
  }
}
function queryDocFiles(q: string, cb: (items: DocCandidate[]) => void): void {
  const kw = q.trim().toLowerCase()
  cb(kw ? docFileCandidates.value.filter((i) =>
    i.value.toLowerCase().includes(kw) || i.file.toLowerCase().includes(kw)
  ) : docFileCandidates.value)
}
function onDocFileSelect(item: DocCandidate): void {
  // 列表显示中文标题，但落库仍写 file_name；同时带出默认页码（可改）
  if (!item) return
  formData.evidence_file = item.file
  if (item.page) formData.evidence_page = item.page
}

const bomRowOptions = ref<{ value: string; label: string }[]>([])
const bomObjectPool = ref<{ value: string; rows: number[] }[]>([])
async function locateBomRows(partNo: string): Promise<void> {
  const kw = partNo.trim()
  if (!kw) { bomRowOptions.value = []; return }
  try {
    const data = await api.bomRows(kw)
    const grouped = new Map<string, number[]>()
    for (const r of data.rows) {
      for (const obj of [r.parent, r.child]) {
        if (!obj.toLowerCase().includes(kw.toLowerCase())) continue
        const arr = grouped.get(obj) ?? []
        if (!arr.includes(r.row_no)) arr.push(r.row_no)
        grouped.set(obj, arr)
      }
    }
    bomObjectPool.value = Array.from(grouped, ([value, rows]) => ({ value, rows }))
    const rows = Array.from(new Set(data.rows.map((r) => r.row_no))).sort((a, b) => a - b)
    bomRowOptions.value = rows.map((n) => ({ value: `BOM_ROW_${n}`, label: `BOM_ROW_${n}（${data.source}）` }))
  } catch {
    bomRowOptions.value = []
  }
}
// 影响对象候选：BOM 节点取自只读快照，文档类取自已登记依据文件。
// 下拉显示中文标题 + 对象号，但落库只写对象号（ref）。
const objectPrefixByType: Record<string, string[]> = {
  WORK_INSTRUCTION: ['WI-', 'SOP-'],
  PROCESS_CARD: ['PC-'],
  GAUGE_LIST: ['GL-'],
}
function objectCandidatePool(): ObjectCandidate[] {
  if (formData.object_type === 'BOM_NODE') {
    return bomObjectPool.value.map((o) => ({ value: o.value, ref: o.value, rows: o.rows }))
  }
  const prefixes = objectPrefixByType[formData.object_type] ?? []
  const seen = new Set<string>()
  return docFileCandidates.value
    .filter((c) => prefixes.some((p) => c.file.toUpperCase().startsWith(p)))
    .map((c) => {
      const ref = c.file.replace(/\.pdf$/i, '')
      return { value: `${c.value}（${ref}）`, ref }
    })
    .filter((c) => {
      if (seen.has(c.ref)) return false
      seen.add(c.ref)
      return true
    })
}
// computed 让弹窗预载 BOM 快照后候选立即刷新；el-select filterable 自带关键字筛选，无需手动过滤。
const objectCandidates = computed<ObjectCandidate[]>(() => objectCandidatePool())
function onObjectRefChange(value: string): void {
  if (!value || formData.object_type !== 'BOM_NODE') return
  // 选中 BOM 对象后自动带出对应行号；手输的自定义值不在候选里则保留原有行号
  const hit = objectCandidates.value.find((o) => o.ref === value)
  if (hit?.rows?.length) {
    formData.evidence_bom_row = hit.rows.map((n) => `BOM_ROW_${n}`).join(',')
  }
}

onMounted(() => {
  void loadEcnOptions()
  void loadDocCandidates()
})

// ---- 增删改 ----
const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const formRef = ref<FormInstance>()
const saving = ref(false)
const formData = reactive({
  object_type: 'BOM_NODE', object_ref: '', evidence_file: '',
  evidence_page: '', evidence_bom_row: '', source: 'manual',
})
// 依据出处必须「文件 + 页码」都非空，BOM 行号只是补充定位，故文件与页码设为必填
const formRules: FormRules = {
  object_type: [{ required: true, message: '请选择对象类型', trigger: 'change' }],
  object_ref: [{ required: true, message: '请输入影响对象', trigger: 'blur' }],
  evidence_file: [{ required: true, message: '请输入依据文件', trigger: 'blur' }],
  evidence_page: [{ required: true, message: '请输入依据页码', trigger: 'blur' }],
}
const OBJECT_TYPE_GUIDE: Record<string, { hint: string; ref: string; evidence: string }> = {
  BOM_NODE: {
    hint: '填被变更影响的零件号或子件号，如 B1-CAL-4821-01。整份清单至少 1 条；依据可选作业指导书或工艺更改说明，BOM 行号只作补充定位。',
    ref: '如 B1-CAL-4821-01（子件号）',
    evidence: '如 作业指导书 / 工艺更改说明',
  },
  WORK_INSTRUCTION: {
    hint: '填作业指导书编号或换版对象，如 WI-B1-CAL-4821-A。整份清单至少 1 条；依据文件必须是对应 WI/SOP，页码必填。',
    ref: '如 WI-B1-CAL-4821-A',
    evidence: '如 作业指导书 · B1-CAL-4821',
  },
  PROCESS_CARD: {
    hint: '填受影响的工序或工序卡，如 OP20 / PC-B1-CAL-4821-A。可选，但变更压装顺序、扭矩时必须补。',
    ref: '如 OP20 / PC-B1-CAL-4821-A',
    evidence: '如 工序卡 · B1-CAL-4821',
  },
  GAUGE_LIST: {
    hint: '填受影响的检具编号或清单，如 G-205 / GL-B1-CAL-4821-A。可选，但扭矩、气密、尺寸检具变更时必须补。',
    ref: '如 G-205 / GL-B1-CAL-4821-A',
    evidence: '如 检具清单 · B1-CAL-4821',
  },
}
const typeGuide = computed(() => OBJECT_TYPE_GUIDE[formData.object_type] ?? {
  hint: '请选择对象类型后查看填写说明。', ref: '选择对象类型后填写', evidence: '选择已登记的依据文件',
})
function onObjectTypeChange(): void {
  // 类型变了，原对象号与 BOM 行号不再适用，避免误挂
  formData.object_ref = ''
  formData.evidence_bom_row = ''
}

function resetForm(): void {
  formData.object_type = 'BOM_NODE'
  formData.object_ref = ''
  formData.evidence_file = ''
  formData.evidence_page = ''
  formData.evidence_bom_row = ''
  formData.source = 'manual'
  bomObjectPool.value = []
  bomRowOptions.value = []
}
function openCreate(): void {
  if (!currentEcn.value) return
  editingId.value = null
  resetForm()
  // 预载当前零件的只读 BOM 对象，打开弹窗即可选，不必先手输关键字
  void locateBomRows(currentEcn.value.part_no ?? '')
  dialogVisible.value = true
}
function openEdit(row: ImpactItem): void {
  editingId.value = row.id
  formData.object_type = row.object_type
  formData.object_ref = row.object_ref
  formData.evidence_file = row.evidence_file ?? ''
  formData.evidence_page = row.evidence_page ?? ''
  formData.evidence_bom_row = row.evidence_bom_row ?? ''
  formData.source = row.source ?? 'manual'
  void locateBomRows(row.object_ref)
  dialogVisible.value = true
}
async function save(): Promise<void> {
  if (!formRef.value || !currentEcn.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    if (editingId.value === null) {
      const payload: ImpactItemCreatePayload = {
        ecn_id: currentEcn.value.id,
        object_type: formData.object_type,
        object_ref: formData.object_ref,
        evidence_file: formData.evidence_file,
        evidence_page: formData.evidence_page,
        evidence_bom_row: formData.evidence_bom_row || null,
        source: formData.source || 'manual',
      }
      await api.createItem(payload)
      logAction('影响项核对', '新增影响项', currentEcn.value.ecn_no,
        `${objectTypeLabel(formData.object_type)}：${formData.object_ref}`, authState.user?.username ?? 'unknown')
      ElMessage.success('已新增影响项')
    } else {
      const payload: ImpactItemUpdatePayload = {
        object_type: formData.object_type,
        object_ref: formData.object_ref,
        evidence_file: formData.evidence_file,
        evidence_page: formData.evidence_page,
        evidence_bom_row: formData.evidence_bom_row || null,
        source: formData.source || 'manual',
      }
      await api.updateItem(editingId.value, payload)
      logAction('影响项核对', '编辑影响项', currentEcn.value.ecn_no,
        `${objectTypeLabel(formData.object_type)}：${formData.object_ref}`, authState.user?.username ?? 'unknown')
      ElMessage.success('已更新影响项')
    }
    dialogVisible.value = false
    await fetchItems()
  } catch {
    // 统一错误提示
  } finally {
    saving.value = false
  }
}
async function onDelete(row: ImpactItem): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认删除影响项「${row.object_ref}」？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api.deleteItem(row.id)
    logAction('影响项核对', '删除影响项', currentEcn.value?.ecn_no ?? '',
      `${objectTypeLabel(row.object_type)}：${row.object_ref}`, authState.user?.username ?? 'unknown')
    ElMessage.success('已删除')
    await fetchItems()
  } catch {
    // 统一错误提示
  }
}

// ---- 提交会签（人工确认点）----
async function onSubmitForSign(): Promise<void> {
  const ecn = currentEcn.value
  if (!ecn) return
  // 二次人工确认：明确告知清单锁定与进入四方会签，防止误点
  try {
    await ElMessageBox.confirm(
      '一旦提交，影响清单将锁定、不再允许增删改，主单将进入四方会签（工艺 → 质量 → 采购 → 车间），'
      + '且后端会强制校验依据出处与 BOM 节点 / 作业指导书必列。确认提交？',
      '提交会签 · 人工二次确认',
      { type: 'warning', confirmButtonText: '确认提交', cancelButtonText: '返回核对' },
    )
  } catch {
    return
  }
  try {
    await api.submitEcn(ecn.id)
    logAction('影响项核对', '提交会签', ecn.ecn_no, `共 ${itemTotal.value} 条影响项，清单锁定`, authState.user?.username ?? 'unknown')
    ElMessage.success('已提交会签，清单锁定')
    await loadEcnOptions()
    await fetchItems()
  } catch {
    // 统一错误提示
  }
}

// ---- 依据回链 ----
const drawerVisible = ref(false)
const currentRow = ref<ImpactItem | null>(null)
const q = ref('')
const hits = ref<DocHit[]>([])
const searching = ref(false)
const preview = ref<DocPreviewData | null>(null)
const pdfOpen = ref(false)
const pdfLoading = ref(false)
const selectedHit = ref<DocHit | null>(null)
const backfilling = ref(false)

function clearPdf(): void {
  pdfOpen.value = false
  pdfLoading.value = false
}
onBeforeUnmount(() => {
  clearPdf()
  stopChatStream()
})
// 是否已触发零件号兜底检索：仅用于界面标注，单次检索最多兜底一次
const widened = ref(false)

function openDrawer(row: ImpactItem): void {
  currentRow.value = row
  // 召回优先：默认检索词优先用影响对象号（object_ref，语料正文里有），
  // 依据文件名只作次选，避免文件名按字面匹配导致零命中。
  q.value = row.object_ref || row.evidence_file || ''
  hits.value = []
  preview.value = null
  clearPdf()
  selectedHit.value = null
  widened.value = false
  drawerTab.value = 'evidence'
  drawerVisible.value = true
  // 只预填检索词，不自动检索：由用户点「检索」按钮触发，避免一进来就跑 RAG
}
// 单次检索：始终带当前 ECN 的零件号过滤（part_no），返回命中列表
async function doSearch(keyword: string): Promise<DocHit[]> {
  const data = await api.searchDocs({
    q: keyword,
    part_no: currentEcn.value?.part_no ?? undefined,
    top_k: 5,
  })
  return data.items ?? []
}
async function runSearch(): Promise<void> {
  if (!q.value.trim()) {
    ElMessage.warning('请输入检索关键词')
    return
  }
  searching.value = true
  preview.value = null
  clearPdf()
  selectedHit.value = null
  widened.value = false
  const keyword = q.value.trim()
  try {
    // 检索走 MCP doc_search（真实 RAG），命中按 file_name / page 列出，不伪造结果
    let result = await doSearch(keyword)
    // 首次零命中：召回优先（漏列不可接受、误列可接受），自动放宽到零件号再检索一次。
    // 只兜底一次：兜底直接调 doSearch，不回到 runSearch，避免无限重试。
    const partNo = currentEcn.value?.part_no?.trim()
    if (result.length === 0 && partNo && partNo !== keyword) {
      widened.value = true
      q.value = partNo
      result = await doSearch(partNo)
    }
    hits.value = result
  } catch {
    hits.value = []
  } finally {
    searching.value = false
  }
}
function onHitClick(row: DocHit): void {
  void onPreview(row)
}
async function onPreview(hit: DocHit): Promise<void> {
  selectedHit.value = hit
  try {
    preview.value = await api.previewDoc({ file_name: hit.file_name, page: hit.page })
  } catch {
    // 404 / 未命中：http.ts 已统一展示 msg，此处清空预览，提示人工核对后回填
    preview.value = null
    clearPdf()
  }
}
function togglePdf(): void {
  // 打开应用内原文视图（不使用浏览器 PDF 插件，避免其内置朗读条在离线环境卡死）。
  pdfOpen.value = true
}

async function openPdfInNewTab(): Promise<void> {
  // PDF 原文件在新标签打开：朗读条即使出现也随标签关闭而消失，不会卡在主流程弹窗里。
  const file = preview.value?.pdf_url
  if (!file) return
  pdfLoading.value = true
  try {
    const blob = await api.fetchPdfBlob(decodeURIComponent(file.split('/').pop() ?? ''))
    const page = preview.value?.pdf_page
    const url = URL.createObjectURL(blob) + (page ? `#page=${page}` : '')
    const win = window.open(url, '_blank', 'noopener')
    if (!win) {
      URL.revokeObjectURL(url)
      ElMessage.warning('浏览器拦截了新标签，请允许弹窗后重试')
    }
  } catch {
    ElMessage.error('PDF 打开失败，请稍后重试')
  } finally {
    pdfLoading.value = false
  }
}

async function backfill(): Promise<void> {
  const row = currentRow.value
  const hit = selectedHit.value
  if (!row || !hit) return
  backfilling.value = true
  try {
    // 只写回「依据文件 + 页码」，PUT /impact-items/{id}；BOM 行号只是补充定位，不单独构成依据
    await api.updateItem(row.id, { evidence_file: hit.file_name, evidence_page: String(hit.page) })
    row.evidence_file = hit.file_name
    row.evidence_page = String(hit.page)
    logAction('影响项核对', '回填依据', currentEcn.value?.ecn_no ?? '',
      `${row.object_ref} ← ${hit.file_name} / ${hit.page}`, authState.user?.username ?? 'unknown')
    ElMessage.success('已用该命中回填依据')
    await fetchItems()
  } catch {
    // 统一错误提示
  } finally {
    backfilling.value = false
  }
}

// ============================================================
// 抽屉内辅助页签：RAG 检索策略 / A-B 对比 / 切块预览 / 多轮问答
// 全部为只读实验或辅助问答，不触碰影响项清单与「回填依据」流程。
// ============================================================
const drawerTab = ref('evidence')
function onDrawerOpen(): void {
  // 页签状态跨开关保留，便于连续实验；切回「依据回链」仍走原有流程
}
function onDrawerClose(): void {
  // 关闭抽屉即终止在途流式问答，避免后台继续追加内容与残留请求
  stopChatStream()
}
async function onDrawerTabChange(name: string | number): Promise<void> {
  if (name === 'strategy' && !strategies.value.available.length) await loadStrategies()
  if (name === 'chat') await scrollChatToBottom()
}

// ---- 检索策略 ----
const strategies = ref<StrategiesData>({ available: [], enabled: [], modules: [] })
const strategyEnabled = ref<string[]>([])
const strategySaving = ref(false)
const strategyMessage = ref('')
function strategyLabel(id: string): string {
  return strategies.value.available.find((s) => s.id === id)?.label ?? id
}
async function loadStrategies(): Promise<void> {
  try {
    strategies.value = await api.getStrategies()
    strategyEnabled.value = [...strategies.value.enabled]
  } catch {
    // http.ts 已统一提示
  }
}
async function saveStrategies(): Promise<void> {
  strategySaving.value = true
  try {
    const res = await api.updateStrategies(strategyEnabled.value)
    strategies.value.enabled = res.enabled
    strategyEnabled.value = [...res.enabled]
    strategyMessage.value = res.message
    ElMessage.success('策略已更新（进程内生效）')
  } catch {
    // http.ts 已统一提示
  } finally {
    strategySaving.value = false
  }
}

// ---- 同题 A/B 对比 ----
const abQuery = ref('')
const abTopK = ref(5)
const abLoading = ref(false)
const abResult = ref<AbCompareData | null>(null)
const beforeKeys = computed<Set<string>>(
  () => new Set((abResult.value?.before.items ?? []).map((it) => `${it.file_name}|${it.page}`)),
)
function isNewAfter(it: AbHit): boolean {
  return !beforeKeys.value.has(`${it.file_name}|${it.page}`)
}
const abDeltaText = computed(() => {
  if (!abResult.value) return ''
  const d = abResult.value.after.returned - abResult.value.before.returned
  if (d > 0) return `启用策略后多命中 ${d} 条`
  if (d < 0) return `启用策略后少命中 ${-d} 条`
  return '命中条数相同（关注排序与分数变化）'
})
const abDeltaClass = computed(() => {
  if (!abResult.value) return ''
  const d = abResult.value.after.returned - abResult.value.before.returned
  return d > 0 ? 'is-up' : d < 0 ? 'is-down' : 'is-same'
})
async function runAb(): Promise<void> {
  if (!abQuery.value.trim()) {
    ElMessage.warning('请输入对比问题')
    return
  }
  abLoading.value = true
  try {
    abResult.value = await api.abCompare({
      q: abQuery.value.trim(),
      part_no: currentEcn.value?.part_no || undefined,
      top_k: abTopK.value,
    })
  } catch {
    abResult.value = null
  } finally {
    abLoading.value = false
  }
}

// ---- 切块预览 ----
const chunkFile = ref('')
const chunkSize = ref(0)
const chunkOverlap = ref(0)
const chunkLoading = ref(false)
const chunkResult = ref<ChunksPreviewData | null>(null)
const docFileNames = computed(() => docFileCandidates.value.map((c) => c.file))
async function runChunkPreview(): Promise<void> {
  if (!chunkFile.value.trim()) {
    ElMessage.warning('请选择或输入语料文件')
    return
  }
  chunkLoading.value = true
  try {
    chunkResult.value = await api.chunksPreview({
      file_name: chunkFile.value.trim(),
      chunk_size: chunkSize.value,
      overlap: chunkOverlap.value,
    })
  } catch {
    chunkResult.value = null
  } finally {
    chunkLoading.value = false
  }
}

// ---- 文档上传解析预览（T1：仅解析预览，不入库）----
const pendingFile = ref<File | null>(null)
const uploading = ref(false)
const uploadResult = ref<UploadResult | null>(null)

// 前端校验口径与后端 /docs/upload 一致：扩展名白名单 / 空文件 / >2MB。
function beforeUpload(file: File): boolean {
  const name = file.name || ''
  const ext = name.slice(name.lastIndexOf('.')).toLowerCase()
  if (!['.txt', '.md', '.json'].includes(ext)) {
    ElMessage.error(`不支持的文件格式 ${ext || '(无扩展名)'}；仅支持 .txt / .md / .json`)
    return false
  }
  if (!file.size) {
    ElMessage.error('文件为空，没有可解析的内容')
    return false
  }
  if (file.size > 2 * 1024 * 1024) {
    ElMessage.error('文件超过 2MB 上限，请压缩后再上传')
    return false
  }
  return true
}
function onUploadChange(file: { raw?: File }): void {
  const raw = file.raw
  if (!raw || !beforeUpload(raw)) {
    pendingFile.value = null
    return
  }
  pendingFile.value = raw
}
async function doUpload(): Promise<void> {
  if (!pendingFile.value) return
  uploading.value = true
  try {
    uploadResult.value = await api.uploadDoc(pendingFile.value)
    ElMessage.success('解析预览完成（未入库）')
  } catch {
    // http.ts 已展示后端 msg（含 1003 业务码）
    uploadResult.value = null
  } finally {
    uploading.value = false
  }
}
function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

// ---- 多轮追问辅助 ----
interface ChatViewMessage extends ChatMessage {
  citations?: ChatCitation[]
}
const chatMessages = ref<ChatViewMessage[]>([])
const chatInput = ref('')
const chatTemplate = ref<ChatTemplate>('engineer')
const chatTemplateText = ref('')
const chatStreamMode = ref(false)
const chatAbort = ref<AbortController | null>(null)
const chatSending = ref(false)
const chatScrollRef = ref<HTMLElement | null>(null)

// ---- 双模板并列对比 ----
const compareLoading = ref(false)
const compareResult = ref<ChatCompareData | null>(null)
const compareQueryHint = computed(() => {
  const typed = chatInput.value.trim()
  if (typed) return `将以输入框当前问题对比：${typed}`
  const last = [...chatMessages.value].reverse().find((m) => m.role === 'user')
  if (last) return `将以最近一次提问对比：${last.content}`
  return '请先在上方输入问题'
})

async function scrollChatToBottom(): Promise<void> {
  await nextTick()
  const el = chatScrollRef.value
  if (el) el.scrollTop = el.scrollHeight
}

function streamTemplateText(): string | null {
  // 仅 custom 模板携带正文，避免给内置模板传多余字段
  return chatTemplate.value === 'custom' ? (chatTemplateText.value.trim() || null) : null
}

// 终止在途流式问答：abort fetch 流并复位发送态。
function stopChatStream(): void {
  if (!chatAbort.value) return
  chatAbort.value.abort()
  chatAbort.value = null
  chatSending.value = false
}
function cancelChatStream(): void {
  stopChatStream()
  const last = chatMessages.value[chatMessages.value.length - 1]
  if (last?.role === 'assistant' && !last.content.includes('[已取消]')) {
    last.content += last.content ? '\n[已取消]' : '[已取消]'
  }
}

async function sendChat(): Promise<void> {
  const q = chatInput.value.trim()
  if (!q || chatSending.value) return
  chatMessages.value.push({ role: 'user', content: q })
  chatInput.value = ''
  await scrollChatToBottom()
  chatSending.value = true

  // 后端只取 user 侧历史作二次检索提示；前端维护完整对话用于展示与发送
  const history: ChatMessage[] = chatMessages.value
    .slice(0, -1)
    .filter((m) => m.role === 'user')
    .slice(-6)
    .map((m) => ({ role: 'user', content: m.content }))

  if (chatStreamMode.value) {
    // 流式：先占位一条空助手消息，逐 delta 追加；引用事件到达后渲染可点击列表。
    chatMessages.value.push({ role: 'assistant', content: '', citations: [] })
    // 取响应式代理引用；直接改裸对象不会触发视图更新
    const assistant = chatMessages.value[chatMessages.value.length - 1]
    const finish = (tail = ''): void => {
      if (tail) assistant.content += tail
      chatAbort.value = null
      chatSending.value = false
      void scrollChatToBottom()
    }
    chatAbort.value = api.chatStream({
      q,
      history,
      template: chatTemplate.value,
      top_k: 5,
      template_text: streamTemplateText(),
      onDelta: (delta) => {
        assistant.content += delta
        void scrollChatToBottom()
      },
      onCitations: (citations) => {
        assistant.citations = citations
      },
      onDone: () => finish(),
      onError: (msg) => finish(`\n[流式问答失败：${msg}]`),
    })
    return
  }

  // 非流式兜底：保留原 /docs/chat 一次性路径
  try {
    const data: ChatData = await api.chatDocs({
      q, history, template: chatTemplate.value, top_k: 5,
      template_text: streamTemplateText(),
    })
    chatMessages.value.push({ role: 'assistant', content: data.answer, citations: data.citations })
  } catch (e) {
    chatMessages.value.push({
      role: 'assistant',
      content: `辅助问答失败：${e instanceof Error ? e.message : String(e)}`,
    })
  } finally {
    chatSending.value = false
    await scrollChatToBottom()
  }
}

async function runChatCompare(): Promise<void> {
  const typed = chatInput.value.trim()
  const last = [...chatMessages.value].reverse().find((m) => m.role === 'user')
  const q = typed || last?.content || ''
  if (!q) {
    ElMessage.warning('请先输入问题，再进行双模板对比')
    return
  }
  const history: ChatMessage[] = chatMessages.value
    .filter((m) => m.role === 'user')
    .slice(-6)
    .map((m) => ({ role: 'user', content: m.content }))
  compareLoading.value = true
  try {
    compareResult.value = await api.chatCompare({
      q, history, top_k: 5, template_text: streamTemplateText(),
    })
  } catch {
    compareResult.value = null
  } finally {
    compareLoading.value = false
  }
}
async function previewCitation(c: ChatCitation): Promise<void> {
  // 复用现有 PDF 预览逻辑；清空 selectedHit，避免辅助问答影响「回填依据」按钮
  clearPdf()
  selectedHit.value = null
  try {
    preview.value = await api.previewDoc({ file_name: c.file_name, page: c.page })
    if (preview.value?.pdf_url) {
      await togglePdf()
    } else {
      ElMessage.info(`该依据仅文本预览：${c.excerpt || c.file_name}`)
    }
  } catch {
    preview.value = null
  }
}
</script>

<style scoped>
.ecn-panel { margin-bottom: 16px; }
.items-table { border-radius: var(--radius-sm); }

/* 对象类型：极简前缀标识，避免满屏彩色标签 */
.obj-type { font-size: 12.5px; color: var(--text-2); font-weight: 500; }
.obj-type.is-bom_node { color: #1f4b8f; }
.obj-type.is-work_instruction { color: #2f6b9d; }
.obj-ref { font-weight: 500; color: var(--text); }
.src-text { font-size: 12.5px; color: var(--muted); }

.form-row :deep(.el-form-item) { margin-bottom: 18px; }

/* 抽屉内部 */
.drawer-panel { margin-bottom: 16px; }
.drawer-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 24px; }
.drawer-toolbar { margin-bottom: 14px; }
.hit-card { padding: 4px; margin-bottom: 16px; }
.hit-empty { border: 1px dashed var(--line-strong); border-radius: var(--radius-sm); margin-bottom: 16px; }
.score { font-variant-numeric: tabular-nums; color: var(--text-2); }

.preview-card { padding: 16px 18px; }
/* 抽屉宽度有限：原文信息固定两列，避免 3+1 落单 */
.preview-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); margin-bottom: 12px; }
.preview-text {
  white-space: pre-wrap; word-break: break-word;
  background: #f8fafc; border: 1px solid var(--line);
  padding: 12px 14px; border-radius: var(--radius-sm);
  max-height: 240px; overflow: auto;
  font-size: 12px; line-height: 1.75; margin: 0; color: var(--text-2);
}
.preview-foot {
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px; margin-top: 12px; flex-wrap: wrap;
}
.type-guide {
  margin-top: 8px; padding: 10px 12px; border-radius: 8px;
  background: var(--color-background-secondary, #F5F7FA);
  font-size: 12px; line-height: 1.6; color: var(--text-2);
}
.field-hint { margin-top: 6px; font-size: 11px; line-height: 1.5; color: var(--text-3, #888780); }
.obj-ref { margin-left: 6px; font-size: 12px; color: var(--text-3, #888780); }
.hit-title { font-size: 13px; color: var(--text-1); }
.hit-file { font-size: 11px; color: var(--text-3); margin-top: 2px; }
.lock-hint { color: var(--color-text-warning, #854F0B); }
:deep(.pdf-dialog .el-dialog__body) { padding: 12px 18px 18px; }
.pdf-dialog-meta {
  display: flex; align-items: center; gap: 10px;
  margin-bottom: 10px; font-size: 13px; color: var(--text-2); flex-wrap: wrap;
}
.pdf-source-link { color: var(--color-text-info, #185FA5); font-size: 12px; }
/* 应用内原文视图：白纸排版，替代浏览器 PDF 插件（其朗读条离线会卡死且无法退出） */
.doc-viewer {
  border: 1px solid var(--line); border-radius: 10px; overflow: hidden;
  background: #fff;
}
.doc-viewer-head {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 10px 16px; background: #f8fafc; border-bottom: 1px solid var(--line);
  font-size: 12.5px; color: var(--text-2);
}
.doc-viewer-file { font-family: "JetBrains Mono", Consolas, monospace; color: var(--text); }
.doc-viewer-page { color: var(--muted); }
.doc-viewer-body {
  min-height: 340px; max-height: 60vh; overflow-y: auto;
  padding: 28px 34px 32px; background: #fff;
}
.doc-para {
  margin: 0; font-size: 14px; line-height: 1.9; color: var(--text);
  white-space: pre-wrap; overflow-wrap: anywhere;
}
.doc-viewer-foot {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 10px 16px; border-top: 1px solid var(--line); background: #fcfdfe;
}

/* ---- 项目二补齐：回答级对比 / 上传预览 / 自定义模板 / 双模板对比 ---- */
.ab-answer { margin-bottom: 12px; }
.ab-answer-label { font-size: 11.5px; color: var(--muted); margin-bottom: 5px; }
.ab-answer-text {
  font-size: 12.5px; line-height: 1.7; color: var(--text-2);
  background: #f8fafc; border: 1px solid var(--line); border-radius: var(--radius-sm);
  padding: 9px 11px; white-space: pre-wrap; word-break: break-word;
  max-height: 160px; overflow: auto;
}

.upload-toolbar { flex-wrap: wrap; }
.upload-file-name {
  flex: 1 1 220px; font-size: 12px; color: var(--text-2);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.upload-result { margin-top: 12px; }
.upload-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 20px; }
.upload-preview-title { font-size: 12px; color: var(--text-2); font-weight: 600; margin: 10px 0 6px; }
.upload-preview {
  white-space: pre-wrap; word-break: break-word; margin: 0;
  background: #f8fafc; border: 1px solid var(--line); border-radius: var(--radius-sm);
  padding: 10px 12px; font-size: 12px; line-height: 1.7; color: var(--text-2);
  max-height: 180px; overflow: auto;
}
.upload-pages { margin-top: 10px; display: flex; flex-direction: column; gap: 6px; }
.upload-page { display: flex; gap: 10px; align-items: baseline; font-size: 12px; color: var(--text-2); }
.upload-page-no { flex: none; color: var(--text-3, #888780); }
.upload-page-text { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.upload-warning { margin-top: 12px; }

.custom-template { margin-bottom: 10px; }
.custom-template-label { font-size: 11.5px; color: var(--muted); margin-bottom: 5px; }
.preview-ctrl-label { font-size: 12.5px; color: var(--text-2); flex: none; }
.preview-note { margin-top: 10px; font-size: 11.5px; color: var(--muted); line-height: 1.5; }

/* 辅助问答辅助布局（流式逐字输出需要可滚动日志） */
.chat-wrap { border: 1px solid var(--line); border-radius: var(--radius-sm); padding: 12px; background: #fff; }
.chat-log { max-height: 360px; overflow: auto; padding-right: 4px; }
.chat-msg { margin-bottom: 12px; }
.chat-role { font-size: 11.5px; color: var(--muted); margin-bottom: 4px; }
.chat-bubble { border-radius: 8px; padding: 8px 11px; background: #f8fafc; border: 1px solid var(--line); }
.chat-msg.is-user .chat-bubble { background: #f4f8fe; border-color: #d6e4f8; }
.chat-text { white-space: pre-wrap; word-break: break-word; }
.chat-text.is-streaming::after {
  content: '▍'; color: var(--brand, #2f6b9d); animation: rag-caret 1s steps(2, start) infinite;
}
@keyframes rag-caret { to { visibility: hidden; } }
.chat-tools { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.chat-compose-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 8px; }
.chat-citations { margin-top: 10px; border-top: 1px dashed var(--line-strong); padding-top: 8px; }
.cit-head { font-size: 11.5px; color: var(--muted); margin-bottom: 5px; }
.cit-item {
  display: flex; align-items: baseline; gap: 8px; width: 100%; text-align: left;
  border: 0; background: transparent; padding: 5px 6px; border-radius: 6px;
  cursor: pointer; font: inherit; color: var(--text-2); font-size: 12px;
}
.cit-item:hover { background: #f4f8fe; }
.cit-idx { flex: none; color: var(--muted); }
.cit-title { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cit-src { flex: none; font-size: 11px; color: var(--muted); }
.cit-open { flex: none; color: var(--color-text-info, #185FA5); font-size: 11.5px; }

.compare-panel { margin-top: 16px; }
.compare-query-hint { font-size: 11.5px; color: var(--muted); margin: -4px 0 10px; line-height: 1.5; }
.compare-result { margin-top: 4px; }
.compare-note {
  font-size: 12.5px; padding: 8px 11px; border-radius: var(--radius-sm);
  margin-bottom: 12px; background: #f4f8fe; border: 1px solid #d6e4f8; color: #1f4b8f;
}
.compare-note.is-diff { background: #fdf9f2; border-color: #f1e0c6; color: #8a4d09; }
.compare-note-q { opacity: 0.85; }
.compare-cols { align-items: start; }
.compare-col {
  border: 1px solid var(--line); border-radius: var(--radius-sm);
  padding: 11px 12px; background: #fff; min-width: 0;
}
.compare-col-head { display: flex; align-items: center; gap: 8px; margin-bottom: 9px; font-size: 12.5px; }
.compare-answer {
  font-size: 12.5px; line-height: 1.75; color: var(--text-2);
  background: #f8fafc; border: 1px solid var(--line); border-radius: var(--radius-sm);
  padding: 10px 11px; white-space: pre-wrap; word-break: break-word; margin-bottom: 10px;
  max-height: 220px; overflow: auto;
}
.ab-badge {
  display: inline-flex; align-items: center; justify-content: center; flex: none;
  min-width: 26px; height: 18px; padding: 0 5px;
  border-radius: var(--radius-pill); font-size: 11px;
  background: #f1f4f9; color: var(--text-2);
}
.ab-badge.is-on { background: #e8f5ef; color: #14614a; }
</style>
