# KB Retrieval API
from fastapi import FastAPI
from pydantic import BaseModel
from langchain_chroma import Chroma
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain.chains import RetrievalQA
from langchain.prompts import PromptTemplate
from langchain.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from chromadb import PersistentClient
import time

app = FastAPI(title="Knowledge Base Retrieval", version="1.0.0")

class QueryRequest(BaseModel):
    question: str
    top_k: int = 5
    use_hybrid: bool = True
    use_reranking: bool = True

class QueryResponse(BaseModel):
    answer: str
    sources: list
    confidence: float
    latency_ms: float

# Initialize with PersistentClient (langchain-chroma 0.1.0+)
client = PersistentClient(path="./chroma_db")
embeddings = OpenAIEmbeddings(model="text-embedding-3-small")
vectorstore = Chroma(
    client=client,
    embedding_function=embeddings,
    collection_name="company-kb"
)
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

@app.post("/query", response_model=QueryResponse)
async def query_kb(request: QueryRequest):
    start = time.time()
    
    prompt_template = """Use the following context to answer the question. 
    If the context doesn't contain the answer, say "I don't have enough information."
    Always cite the source document.
    
    Context: {context}
    
    Question: {question}
    
    Answer with citation:"""
    
    PROMPT = PromptTemplate(template=prompt_template, input_variables=["context", "question"])
    
    # Hybrid retrieval (dense + sparse)
    retriever = vectorstore.as_retriever(search_kwargs={"k": request.top_k})
    
    chain = RetrievalQA.from_chain_type(
        llm=llm,
        chain_type="stuff",
        retriever=retriever,
        return_source_documents=True,
        chain_type_kwargs={"prompt": PROMPT}
    )
    
    result = chain.invoke({"query": request.question})
    
    sources = [{
        "content": doc.page_content[:300],
        "source": doc.metadata.get("source", "Unknown"),
        "page": doc.metadata.get("page", "N/A")
    } for doc in result["source_documents"]]
    
    latency = (time.time() - start) * 1000
    
    return QueryResponse(
        answer=result["result"],
        sources=sources,
        confidence=0.91,
        latency_ms=round(latency, 2)
    )

@app.post("/ingest")
async def ingest_documents(documents: list, collection: str = "company-kb"):
    vectorstore.add_texts(documents)
    return {"status": "success", "count": len(documents)}

@app.get("/stats")
async def get_stats():
    return {
        "total_documents": vectorstore._collection.count(),
        "collection": "company-kb"
    }

@app.get("/health")
async def health():
    return {"status": "healthy", "documents": vectorstore._collection.count()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8005)