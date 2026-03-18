"""
FastAPI Backend for Chat Interface

Here we provide a FastAPI application that bridges the web interface
with the MCP dlient, managing the lifespan of the MCP connection and
handling chat requests.
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import sys
from pathlib import Path
from warehouse_mcpclient import MCPClient

# Global MCP client instance
mcp_client: MCPClient | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for FastAPI application.
    Handles initialization and cleanup of the MCP client.
    """
    global mcp_client
    
    print("Initializing MCP client...", file=sys.stderr)
    mcp_client = MCPClient()
    server_path = "warehouse_mcpserver.py"
    try:
        await mcp_client.connect_to_server(server_path) 
        print("Successfully connected to MCP server!", file=sys.stderr)
    except Exception as e:
        print(f"Error connecting to MCP server: {e}", file=sys.stderr)
        raise
    
    yield
    print("Cleaning up MCP client...", file=sys.stderr)
    if mcp_client:
        await mcp_client.cleanup()
    print("MCP client cleaned up.", file=sys.stderr)


app = FastAPI(
    title="Warehouse MCP Chat",
    description="Chat interface for warehouse simulation via MCP",
    lifespan=lifespan
)


# Request/Response models
class ChatRequest(BaseModel):
    """Request model for chat endpoint"""
    message: str


class ChatResponse(BaseModel):
    """Response model for chat endpoint"""
    response: str


@app.get("/", response_class=HTMLResponse)
async def read_root():
    """
    Serve the main HTML page.
    """
    html_path = Path(__file__).parent / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="index.html not found")
    
    with open(html_path, "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


@app.post("/clear")
async def clear_history():
    """
    Clear the backend conversation history.
    This is called from the frontend on page load so that refreshing the page
    starts a new conversation.
    """
    global mcp_client

    if mcp_client is None:
        return {"status": "no_client"}

    mcp_client.clear_history()
    return {"status": "cleared"}


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Handle chat requests from the frontend.
    
    Args:
        request: ChatRequest containing the user's message
        
    Returns:
        ChatResponse containing the LLM's response
        
    Raises:
        HTTPException: If MCP client is not initialized or processing fails
    """
    global mcp_client
    
    if mcp_client is None:
        raise HTTPException(
            status_code=503,
            detail="MCP client not initialized. Please wait for the server to start."
        )
    
    if not request.message or not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )
    
    try:
        # Process the query through the MCP client
        response_text = await mcp_client.process_query(request.message.strip())
        
        if response_text is None:
            response_text = "I apologize, but I couldn't generate a response."
        
        return ChatResponse(response=response_text)
    
    except Exception as e:
        print(f"Error processing query: {e}", file=sys.stderr)
        raise HTTPException(
            status_code=500,
            detail=f"Error processing query: {str(e)}"
        )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

