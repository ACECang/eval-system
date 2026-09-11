"""
RAG知识库模块（升级版）
支持文档上传、智能文本切片、混合检索（TF-IDF + BM25）
纯 Python 实现，零外部依赖
"""

import os
import re
import json
import math
import hashlib
from collections import Counter
from typing import List, Dict, Tuple, Optional
from pathlib import Path


class BM25Retriever:
    """
    BM25 检索器（Okapi BM25）
    比 TF-IDF 更适合短文本匹配，k1=1.5, b=0.75
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus_tokens: List[List[str]] = []
        self.doc_freq: Dict[str, int] = {}
        self.avgdl: float = 0.0
        self.N: int = 0

    def _tokenize(self, text: str) -> List[str]:
        """中文逐字 + 英文分词 + 双字组合（bigram）"""
        tokens = []
        i = 0
        while i < len(text):
            ch = text[i]
            if '\u4e00' <= ch <= '\u9fff':
                tokens.append(ch)
                # 双字 bigram
                if i + 1 < len(text) and '\u4e00' <= text[i+1] <= '\u9fff':
                    tokens.append(text[i:i+2])
                i += 1
            elif ch.isalnum():
                j = i
                while j < len(text) and text[j].isalnum():
                    j += 1
                tokens.append(text[i:j].lower())
                i = j
            else:
                i += 1
        return tokens

    def fit(self, documents: List[str]):
        """构建索引"""
        self.corpus_tokens = [self._tokenize(d) for d in documents]
        self.N = len(documents)
        self.doc_freq = {}
        for tokens in self.corpus_tokens:
            for tok in set(tokens):
                self.doc_freq[tok] = self.doc_freq.get(tok, 0) + 1
        lengths = [len(t) for t in self.corpus_tokens]
        self.avgdl = sum(lengths) / max(self.N, 1)

    def score(self, query: str, doc_idx: int) -> float:
        """计算 BM25 分数"""
        qtokens = self._tokenize(query)
        if not qtokens or doc_idx >= len(self.corpus_tokens):
            return 0.0
        dtokens = self.corpus_tokens[doc_idx]
        dl = len(dtokens)
        tf_map = Counter(dtokens)
        score = 0.0
        for qt in qtokens:
            if qt not in self.doc_freq:
                continue
            idf = math.log((self.N - self.doc_freq[qt] + 0.5) /
                           (self.doc_freq[qt] + 0.5) + 1)
            tf = tf_map.get(qt, 0)
            tf_norm = (tf * (self.k1 + 1)) / (
                tf + self.k1 * (1 - self.b + self.b * dl / max(self.avgdl, 1))
            )
            score += idf * tf_norm
        return score

    def search(self, query: str, top_k: int = 5) -> List[Tuple[int, float]]:
        """返回 (index, score) 列表，按分数降序"""
        if self.N == 0:
            return []
        scores = [(i, self.score(query, i)) for i in range(self.N)]
        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:top_k]


class SimpleVectorStore:
    """基于 TF-IDF + BM25 混合检索的向量存储（无依赖）"""

    def __init__(self, store_path: str = None):
        self.chunks: List[Dict] = []
        self.store_path = store_path
        self.bm25 = BM25Retriever()
        self._bm25_dirty = True  # 标记是否需要重建 BM25 索引
        if store_path and os.path.exists(store_path):
            self._load()

    def _rebuild_bm25(self):
        """重建 BM25 索引"""
        if self._bm25_dirty and self.chunks:
            self.bm25.fit([c["text"] for c in self.chunks])
            self._bm25_dirty = False

    def _tokenize(self, text: str) -> List[str]:
        """中文逐字 + 英文分词"""
        tokens = []
        for char in text:
            if '\u4e00' <= char <= '\u9fff':
                tokens.append(char)
            elif char.isalnum():
                tokens.append(char.lower())
        return tokens

    def _tfidf_scores(self, query: str) -> List[Tuple[int, float]]:
        """TF-IDF 余弦相似度打分"""
        all_texts = [query] + [c["text"] for c in self.chunks]
        all_tokens = [self._tokenize(t) for t in all_texts]
        vocab_set: set = set()
        for toks in all_tokens:
            vocab_set.update(toks)
        vocab = list(vocab_set)

        def vec(toks):
            tf = Counter(toks)
            n = max(len(toks), 1)
            return [tf.get(w, 0) / n for w in vocab]

        q_vec = vec(all_tokens[0])
        scores = []
        for i, chunk in enumerate(self.chunks):
            c_vec = vec(all_tokens[i + 1])
            dot = sum(a * b for a, b in zip(q_vec, c_vec))
            na = math.sqrt(sum(a * a for a in q_vec))
            nb = math.sqrt(sum(b * b for b in c_vec))
            sim = dot / (na * nb) if na * nb > 0 else 0.0
            scores.append((i, sim))
        return scores

    def add_chunks(self, chunks: List[Dict]):
        """添加文本块"""
        self.chunks.extend(chunks)
        self._bm25_dirty = True
        if self.store_path:
            self._save()

    def search(self, query: str, top_k: int = 5) -> List[Dict]:
        """
        混合检索（BM25 + TF-IDF 融合）
        BM25 擅长关键词精确匹配，TF-IDF 擅长语义分布
        """
        if not self.chunks:
            return []

        self._rebuild_bm25()

        # BM25 分数
        bm25_scores = dict(self.bm25.search(query, top_k=min(top_k * 3, len(self.chunks))))

        # TF-IDF 分数
        tfidf_raw = self._tfidf_scores(query)
        max_tfidf = max((s for _, s in tfidf_raw), default=1) or 1
        tfidf_scores = {i: s / max_tfidf for i, s in tfidf_raw}

        # 归一化 BM25
        max_bm25 = max(bm25_scores.values(), default=1) or 1
        bm25_norm = {i: s / max_bm25 for i, s in bm25_scores.items()}

        # 融合（0.6 BM25 + 0.4 TF-IDF）
        combined = {}
        for i in range(len(self.chunks)):
            combined[i] = 0.6 * bm25_norm.get(i, 0) + 0.4 * tfidf_scores.get(i, 0)

        ranked = sorted(combined.items(), key=lambda x: x[1], reverse=True)
        return [self.chunks[i] for i, _ in ranked[:top_k]]

    def clear(self):
        self.chunks = []
        self.bm25 = BM25Retriever()
        self._bm25_dirty = True
        if self.store_path and os.path.exists(self.store_path):
            os.remove(self.store_path)

    def _save(self):
        os.makedirs(os.path.dirname(self.store_path), exist_ok=True)
        with open(self.store_path, "w", encoding="utf-8") as f:
            json.dump(self.chunks, f, ensure_ascii=False, indent=2)

    def _load(self):
        with open(self.store_path, "r", encoding="utf-8") as f:
            self.chunks = json.load(f)


class RAGManager:
    """
    RAG知识库管理器（升级版）
    新增：
    - 语义感知分块（按段落/标题/Q&A结构分块）
    - BM25 + TF-IDF 混合检索
    - 上下文窗口扩展（返回前后邻块）
    - 知识点专项索引（直接从 Prompt FAQ 建索引）
    """

    def __init__(self, store_dir: str = "data/rag"):
        self.store_dir = store_dir
        os.makedirs(store_dir, exist_ok=True)
        store_path = os.path.join(store_dir, "chunks.json")
        self.vector_store = SimpleVectorStore(store_path)
        self.documents: List[Dict] = []
        self._load_doc_meta()

    def _load_doc_meta(self):
        meta_path = os.path.join(self.store_dir, "doc_meta.json")
        if os.path.exists(meta_path):
            with open(meta_path, "r", encoding="utf-8") as f:
                self.documents = json.load(f)

    def _save_doc_meta(self):
        meta_path = os.path.join(self.store_dir, "doc_meta.json")
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(self.documents, f, ensure_ascii=False, indent=2)

    def _clean_text(self, text: str) -> str:
        """文本清洗"""
        text = re.sub(r'\n{3,}', '\n\n', text)
        text = re.sub(r' {2,}', ' ', text)
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
        return text.strip()

    def _split_semantic(self, text: str) -> List[Dict]:
        """
        语义感知分块策略：
        1. 优先按 Markdown 标题分块
        2. 其次按 Q&A 对分块
        3. 最后按段落+滑动窗口分块
        每块包含 chunk_type 标记
        """
        text = self._clean_text(text)
        chunks = []

        # 策略1: Markdown 标题分块
        heading_pattern = re.compile(r'^#{1,3}\s+.+$', re.MULTILINE)
        headings = list(heading_pattern.finditer(text))
        if len(headings) >= 2:
            for i, match in enumerate(headings):
                start = match.start()
                end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
                block = text[start:end].strip()
                if len(block) > 20:
                    chunks.append({"text": block, "chunk_type": "heading_section"})
            if chunks:
                return chunks

        # 策略2: Q&A 对分块
        qa_pattern = re.compile(
            r'(?:Q|问|Q\d+)[：:]\s*(.+?)(?:\n|$)',
            re.MULTILINE | re.IGNORECASE
        )
        qa_matches = list(qa_pattern.finditer(text))
        if len(qa_matches) >= 2:
            for i, match in enumerate(qa_matches):
                start = match.start()
                end = qa_matches[i + 1].start() if i + 1 < len(qa_matches) else len(text)
                block = text[start:end].strip()
                if len(block) > 10:
                    chunks.append({"text": block, "chunk_type": "qa_pair"})
            if chunks:
                return chunks

        # 策略3: 段落分块（按双换行）
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        if len(paragraphs) > 1:
            current = ""
            for para in paragraphs:
                if len(current) + len(para) < 500:
                    current = current + "\n\n" + para if current else para
                else:
                    if current:
                        chunks.append({"text": current, "chunk_type": "paragraph"})
                    current = para
            if current:
                chunks.append({"text": current, "chunk_type": "paragraph"})
            if chunks:
                return chunks

        # 策略4: 滑动窗口（兜底）
        chunk_size, overlap = 400, 80
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            if end < len(text):
                for sep in ['。', '！', '？', '\n', '，', '；']:
                    pos = text.rfind(sep, start, end)
                    if pos > start + chunk_size // 2:
                        end = pos + 1
                        break
            chunks.append({"text": text[start:end], "chunk_type": "sliding_window"})
            start = end - overlap if end - overlap > start else end

        return chunks

    def add_document(self, filename: str, content: str) -> Dict:
        """添加文档到知识库（语义切片）"""
        doc_id = hashlib.md5(f"{filename}{content[:100]}".encode()).hexdigest()[:8]

        # 语义切片
        raw_chunks = self._split_semantic(content)
        chunks = [
            {
                "id": f"{doc_id}_{i}",
                "doc_id": doc_id,
                "filename": filename,
                "text": c["text"],
                "chunk_index": i,
                "chunk_type": c.get("chunk_type", "unknown"),
                "prev_id": f"{doc_id}_{i-1}" if i > 0 else None,
                "next_id": f"{doc_id}_{i+1}" if i < len(raw_chunks) - 1 else None,
            }
            for i, c in enumerate(raw_chunks)
        ]

        self.vector_store.add_chunks(chunks)

        doc_meta = {
            "doc_id": doc_id,
            "filename": filename,
            "chunk_count": len(chunks),
            "char_count": len(content),
            "chunk_types": list(set(c["chunk_type"] for c in chunks))
        }
        self.documents.append(doc_meta)
        self._save_doc_meta()

        return {"doc_id": doc_id, "chunks": len(chunks), "chars": len(content)}

    def add_prompt_knowledge(self, qa_list: List[Dict], source_name: str = "PromptFAQ"):
        """
        直接从 Prompt 的 Knowledge Points 建立知识库索引
        qa_list: [{"question": "...", "answer": "..."}, ...]
        """
        doc_id = hashlib.md5(f"prompt_kb_{source_name}".encode()).hexdigest()[:8]
        chunks = []
        for i, item in enumerate(qa_list):
            if isinstance(item, dict):
                q = item.get("question", item.get("point", ""))
                a = item.get("answer", "")
                text = f"问：{q}\n答：{a}" if a else q
            else:
                text = str(item)

            if text.strip():
                chunks.append({
                    "id": f"{doc_id}_qa_{i}",
                    "doc_id": doc_id,
                    "filename": source_name,
                    "text": text,
                    "chunk_index": i,
                    "chunk_type": "qa_pair",
                    "prev_id": None,
                    "next_id": None,
                })

        if chunks:
            self.vector_store.add_chunks(chunks)
            self.documents.append({
                "doc_id": doc_id,
                "filename": source_name,
                "chunk_count": len(chunks),
                "char_count": sum(len(c["text"]) for c in chunks),
                "chunk_types": ["qa_pair"]
            })
            self._save_doc_meta()

        return {"doc_id": doc_id, "chunks": len(chunks)}

    def search(self, query: str, top_k: int = 5, with_context: bool = True) -> str:
        """
        混合检索并返回格式化上下文
        with_context: 是否扩展前后邻块（上下文窗口扩展）
        """
        results = self.vector_store.search(query, top_k=top_k)
        if not results:
            return ""

        # 上下文窗口扩展：补充命中块的前后邻块
        if with_context and len(self.vector_store.chunks) > top_k:
            chunk_map = {c["id"]: c for c in self.vector_store.chunks}
            extended = list(results)
            seen_ids = {c["id"] for c in results}
            for chunk in results[:2]:  # 只对前2名扩展邻块
                prev_id = chunk.get("prev_id")
                next_id = chunk.get("next_id")
                if prev_id and prev_id in chunk_map and prev_id not in seen_ids:
                    extended.append(chunk_map[prev_id])
                    seen_ids.add(prev_id)
                if next_id and next_id in chunk_map and next_id not in seen_ids:
                    extended.append(chunk_map[next_id])
                    seen_ids.add(next_id)
            results = extended

        # 按文档和块序号排序，保持阅读顺序
        results.sort(key=lambda c: (c.get("doc_id", ""), c.get("chunk_index", 0)))

        context_parts = []
        for r in results:
            label = r.get("filename", "知识库")
            chunk_type = r.get("chunk_type", "")
            type_tag = f"[{chunk_type}]" if chunk_type else ""
            context_parts.append(f"【{label}】{type_tag}\n{r['text']}")

        return "\n\n---\n\n".join(context_parts)

    def search_raw(self, query: str, top_k: int = 5) -> List[Dict]:
        """返回原始检索结果列表（用于评测）"""
        return self.vector_store.search(query, top_k=top_k)

    def get_all_documents(self) -> List[Dict]:
        return self.documents

    def clear_all(self):
        self.vector_store.clear()
        self.documents = []
        self._save_doc_meta()


class MultiRAGManager:
    """
    多知识库管理器
    支持创建、切换、删除多个独立知识库，每个知识库拥有独立存储路径。
    """

    def __init__(self, base_dir: str = "data/rag"):
        self.base_dir = base_dir
        os.makedirs(base_dir, exist_ok=True)
        self.registry_path = os.path.join(base_dir, "kb_registry.json")
        self.knowledge_bases: Dict[str, Dict] = {}  # kb_id -> {name, created_at, ...}
        self._instances: Dict[str, RAGManager] = {}  # kb_id -> RAGManager instance
        self._load_registry()
        # 如果没有知识库，创建一个默认的
        if not self.knowledge_bases:
            self.create_kb("默认知识库")

    def _load_registry(self):
        if os.path.exists(self.registry_path):
            with open(self.registry_path, "r", encoding="utf-8") as f:
                self.knowledge_bases = json.load(f)

    def _save_registry(self):
        with open(self.registry_path, "w", encoding="utf-8") as f:
            json.dump(self.knowledge_bases, f, ensure_ascii=False, indent=2)

    def create_kb(self, name: str, description: str = "") -> Dict:
        """创建新知识库"""
        import time as _time
        kb_id = hashlib.md5(f"{name}_{_time.time()}".encode()).hexdigest()[:10]
        kb_dir = os.path.join(self.base_dir, kb_id)
        os.makedirs(kb_dir, exist_ok=True)
        info = {
            "kb_id": kb_id,
            "name": name,
            "description": description,
            "created_at": _time.strftime("%Y-%m-%d %H:%M:%S"),
            "doc_count": 0,
        }
        self.knowledge_bases[kb_id] = info
        self._save_registry()
        return info

    def delete_kb(self, kb_id: str) -> bool:
        """删除知识库"""
        import shutil
        if kb_id not in self.knowledge_bases:
            return False
        kb_dir = os.path.join(self.base_dir, kb_id)
        if os.path.exists(kb_dir):
            shutil.rmtree(kb_dir)
        del self.knowledge_bases[kb_id]
        self._instances.pop(kb_id, None)
        self._save_registry()
        return True

    def rename_kb(self, kb_id: str, new_name: str) -> bool:
        """重命名知识库"""
        if kb_id not in self.knowledge_bases:
            return False
        self.knowledge_bases[kb_id]["name"] = new_name
        self._save_registry()
        return True

    def list_kbs(self) -> List[Dict]:
        """列出所有知识库"""
        result = []
        for kb_id, info in self.knowledge_bases.items():
            mgr = self.get_instance(kb_id)
            info_copy = dict(info)
            info_copy["doc_count"] = len(mgr.get_all_documents())
            result.append(info_copy)
        return result

    def get_instance(self, kb_id: str) -> RAGManager:
        """获取指定知识库的 RAGManager 实例"""
        if kb_id not in self._instances:
            kb_dir = os.path.join(self.base_dir, kb_id)
            os.makedirs(kb_dir, exist_ok=True)
            self._instances[kb_id] = RAGManager(kb_dir)
        return self._instances[kb_id]

    def get_default_kb_id(self) -> str:
        """获取默认知识库 ID（第一个）"""
        if self.knowledge_bases:
            return list(self.knowledge_bases.keys())[0]
        info = self.create_kb("默认知识库")
        return info["kb_id"]

    def search(self, query: str, kb_id: str = None, top_k: int = 5) -> str:
        """在指定知识库中检索（默认使用第一个知识库）"""
        if not kb_id:
            kb_id = self.get_default_kb_id()
        mgr = self.get_instance(kb_id)
        return mgr.search(query, top_k=top_k)

    def search_multi(self, query: str, kb_ids: List[str] = None, top_k: int = 5) -> str:
        """在多个知识库中联合检索"""
        if not kb_ids:
            kb_ids = list(self.knowledge_bases.keys())
        all_results = []
        for kb_id in kb_ids:
            if kb_id in self.knowledge_bases:
                mgr = self.get_instance(kb_id)
                raw = mgr.search_raw(query, top_k=top_k)
                for r in raw:
                    r["_kb_id"] = kb_id
                    r["_kb_name"] = self.knowledge_bases[kb_id].get("name", "")
                all_results.extend(raw)
        # 简单按 chunk_index 去重后返回格式化文本
        if not all_results:
            return ""
        context_parts = []
        for r in all_results[:top_k]:
            kb_name = r.get("_kb_name", "知识库")
            label = r.get("filename", kb_name)
            chunk_type = r.get("chunk_type", "")
            type_tag = f"[{chunk_type}]" if chunk_type else ""
            context_parts.append(f"【{kb_name}/{label}】{type_tag}\n{r['text']}")
        return "\n\n---\n\n".join(context_parts)

    def get_all_documents(self, kb_id: str = None) -> List[Dict]:
        """获取指定知识库的所有文档列表"""
        if not kb_id:
            kb_id = self.get_default_kb_id()
        mgr = self.get_instance(kb_id)
        return mgr.get_all_documents()

    def add_prompt_knowledge(self, qa_list, source_name: str = "PromptFAQ", kb_id: str = None):
        """向指定知识库添加 Prompt 知识"""
        if not kb_id:
            kb_id = self.get_default_kb_id()
        mgr = self.get_instance(kb_id)
        return mgr.add_prompt_knowledge(qa_list, source_name)
