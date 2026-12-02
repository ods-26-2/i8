"""Persisted reference-normal model."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import numpy as np

@dataclass
class NormalModel:
    product_id: str
    model_version: str
    feature_extractor: str
    weights: str
    image_count: int
    embedding_dim: int
    mean: list[float]
    std: list[float]
    created_at: str
    preprocessing_version: str = "imagenet-resnet18-v1"
    # std_euclidean: distância à média (histórico); knn_cosine: maior cosseno com as referências normais;
    # logistic_conformity: probabilidade de conforme por regressão logística (conformes x defeitos de treino).
    method: str = "std_euclidean"
    references: list[list[float]] | None = None
    coef: list[float] | None = None
    intercept: float | None = None

    @classmethod
    def build(cls, embeddings, product_id, model_version, feature_extractor, weights, method="std_euclidean"):
        values=np.asarray(embeddings,dtype=np.float64)
        if values.ndim!=2 or 0 in values.shape or not np.isfinite(values).all(): raise ValueError("embeddings inválidos")
        if not all(isinstance(s,str) and s.strip() for s in (product_id,model_version,feature_extractor,weights)): raise ValueError("metadados inválidos")
        if method not in ("std_euclidean","knn_cosine"): raise ValueError("método normal desconhecido")
        refs=None
        if method=="knn_cosine":
            norms=np.linalg.norm(values,axis=1,keepdims=True)
            if (norms<=0).any(): raise ValueError("embedding nulo não serve de referência")
            refs=(values/norms).round(6).tolist()
        return cls(product_id,model_version,feature_extractor,weights,values.shape[0],values.shape[1],values.mean(axis=0).tolist(),values.std(axis=0).tolist(),datetime.now(timezone.utc).isoformat(),method=method,references=refs)
    @classmethod
    def build_logistic(cls, embeddings, conforming, product_id, model_version, feature_extractor, weights, *, l2=1e-3, steps=2000, lr=0.5):
        """Treino determinístico (gradiente descendente) sobre embeddings normalizados; score = P(conforme)."""
        values=np.asarray(embeddings,dtype=np.float64); target=np.asarray(conforming,dtype=np.float64)
        if values.ndim!=2 or len(values)!=len(target) or not np.isfinite(values).all(): raise ValueError("embeddings inválidos")
        if target.min()==target.max(): raise ValueError("logistic_conformity requer conformes e defeitos no treino")
        x=values/np.maximum(np.linalg.norm(values,axis=1,keepdims=True),1e-12); w=np.zeros(x.shape[1]); b=0.0
        for _ in range(steps):
            z=1/(1+np.exp(-(x@w+b))); g=z-target; w-=lr*(x.T@g/len(x)+l2*w); b-=lr*float(g.mean())
        normal=values[target==1]
        return cls(product_id,model_version,feature_extractor,weights,int(len(values)),values.shape[1],normal.mean(axis=0).tolist(),normal.std(axis=0).tolist(),datetime.now(timezone.utc).isoformat(),method="logistic_conformity",coef=w.round(8).tolist(),intercept=round(b,8))
    def save(self,path:Path):
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("x",encoding="utf-8") as stream: json.dump(asdict(self),stream,ensure_ascii=False,indent=2,allow_nan=False); stream.write("\n")
    @classmethod
    def load(cls,path:Path):
        with path.open(encoding="utf-8") as stream: value=cls(**json.load(stream))
        if value.embedding_dim!=len(value.mean) or value.embedding_dim!=len(value.std) or value.image_count<1 or not np.isfinite(value.mean).all() or not np.isfinite(value.std).all(): raise ValueError("artefato normal inválido")
        if value.preprocessing_version!="imagenet-resnet18-v1": raise ValueError("pré-processamento incompatível")
        if value.method=="knn_cosine":
            refs=np.asarray(value.references or [],dtype=np.float64)
            if refs.shape!=(value.image_count,value.embedding_dim) or not np.isfinite(refs).all(): raise ValueError("referências normais inválidas")
        elif value.method=="logistic_conformity":
            if value.coef is None or value.intercept is None or len(value.coef)!=value.embedding_dim or not np.isfinite(value.coef).all() or not np.isfinite(value.intercept): raise ValueError("coeficientes de conformidade inválidos")
        elif value.method!="std_euclidean": raise ValueError("método normal desconhecido")
        return value
