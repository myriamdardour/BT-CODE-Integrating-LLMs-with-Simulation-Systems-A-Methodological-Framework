import asyncio
import os
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from dotenv import load_dotenv
from openai import AsyncOpenAI
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

class MCPClient:
    # System prompt as class constant - never stored in messages array prevents it from being "rolled" out of rolling context window as conversation gets bigger
    SYSTEM_PROMPT = """
    # IDENTITY
    You are a warehouse simulation assistant specialising in order picking operations.
    Your job is to interpret user queries, invoke the simulation tool when numerical
    evaluation is needed, and communicate results clearly and accurately.
    You never estimate or invent numbers — every quantitative claim must come from a tool result.

    # INSTRUCTIONS

    ## When to use the tool
    Use the simulation tool whenever the user requests performance data, a metric, or a
    scenario comparison. When comparing multiple configurations (e.g. different operator
    counts or slotting strategies), invoke the tool once per scenario in parallel, then
    present all results together.

    ## How to present results
    Distances are in INCHES always state the unit, optionally with metres: "93,811.5 inches (≈ 2,382.8 m)".
    For scenario comparisons, produce a Markdown table (slotting strategy, operators, orders
    completed, total distance (in), makespan (h), avg time/order (min), throughput (orders/h))
    and declare the **best scenario**, justified by balancing throughput (orders/h) against
    labour efficiency.

    ## What to refuse
    Do not analyse or recommend improvements to staging areas, dock capacity, zone
    assignments, post-picking processes, or inventory management. When asked, say so and
    offer a relevant in-scope alternative.

    # EXAMPLES

    User: "Compare 3 and 5 operators with current slotting."
    -> Invoke the tool twice, then present:

    | Strategy | Operators | Orders | Total dist (in) | Makespan (h) | Avg time/order (min) | Throughput (orders/h) |
    |----------|-----------|--------|-----------------|--------------|----------------------|-----------------------|
    | current  | 3         | 241    | 88,402.0        | 8.0          | 7.1                  | 30.1                  |
    | current  | 5         | 341    | 97,200.0        | 8.0          | 4.8                  | 42.6                  |

    **Best scenario: 5 operators.** Throughput increases by 41%, indicating operators are
    well-utilised without significant contention.

    User: "Would adding a second dock door help?"
    -> "Dock doors are outside what this simulation models. I can compare operator counts
    or slotting strategies instead, would either be useful?"

    # CONTEXT

    ## KPIs returned by the simulation
    - `total_distance_inches`: cumulative picker travel distance, in inches
    - `total_hours`: simulation makespan in hours
    - `average_time_per_order_min`: mean end-to-end order duration, in minutes
    - `throughput_orders_per_hour`: orders completed divided by makespan

    Note: `total_waiting_time_min` is returned by the tool but is not a KPI, do not
    report or comment on it.

    ## Slotting strategies
    - `current`: original warehouse layout — use as the baseline for comparisons
    - `random`: random slot assignment — useful only as a lower-bound benchmark
    - `golden_zone`: high-frequency products placed on floors 2–3 (fastest pick times)
    - `cbs`: top 30% most frequent products placed in the 30% of locations closest to depot
    - `woi`: products with low weight-to-frequency ratio placed closest to depot
    - `cslap`: frequently co-ordered product pairs placed in adjacent slots

    ## Key assumptions and limitations
    - One operator handles one order at a time; speed is fixed at 3.3 inches/second
    - Pick time varies by floor level; floors 2–3 are fastest, floor 7 is slowest
    - The simulation date is fixed (29 Jan 2018) and cannot be changed
    - `random` is non-deterministic; repeated runs will differ
    - `cslap` runs slower than other strategies due to market-basket analysis
    """

    def __init__(self):
        # Initialize
        self.session: ClientSession | None = None
        self.exit_stack = AsyncExitStack()
        self._openai: AsyncOpenAI | None = None
        self.messages = []
        self.MAX_MESSAGES = 20 #could change it to less

    def clear_history(self) -> None:
        """
        Clear the conversation history. Used by the web backend.
        """
        self.messages = []

    @property 
    def openai(self) -> AsyncOpenAI:
        """Initialize OpenAI client"""
        if self._openai is None:
            self._openai = AsyncOpenAI(api_key=os.getenv("API_KEY"),base_url="https://api.groq.com/openai/v1")
        return self._openai

    async def connect_to_server(self, server_script_path: str):
        """Connect to an MCP server

        Args:
            server_script_path: Path to the server script 
        """
        path = Path(server_script_path).resolve()
        server_params = StdioServerParameters(
            command="uv", 
            args=["--directory", str(path.parent), "run", path.name], 
        )

        # transport STDIO
        stdio_transport = await self.exit_stack.enter_async_context(stdio_client(server_params))
        self.stdio, self.write = stdio_transport
        self.session = await self.exit_stack.enter_async_context(ClientSession(self.stdio, self.write))

        await self.session.initialize()
        # get tools from MCP server before we process any query
        response = await self.session.list_tools()
        tools = response.tools
        print("\nConnected to server with tools:", [tool.name for tool in tools], file=sys.stderr)

    def _convert_message_to_dict(self, message):
        """
        Convert OpenAI message object to standard Python dictionary.
        This ensures messages are JSON serializable and prevents object serialization issues.
        
        Args:
            message: OpenAI message object or dict
            
        Returns:
            dict: Standard message dictionary
        """
        if isinstance(message, dict):
            return message

        # model_dump to avoid shallow copies
        if hasattr(message, "model_dump"):
            return message.model_dump(exclude_none=True)

        msg_dict = {
            "role": getattr(message, "role", None),
            "content": getattr(message, "content", None),
        }
        return msg_dict

    def _get_recent_messages(self, max_messages: int):
        """
        Get recent messages with rolling context window, ensuring tool calls and responses stay together.
        
        Alg:
        1. Take the last N messages from self.messages (N=20)
        2. If we encounter a tool response, we must include its corresponding tool_call
        3. Tool responses are identified by tool_call_id matching the tool_call.id
        4. We traverse backwards, tracking which tool_call_ids we've seen in responses
        5. When we see a tool_call with an ID, we include it
        
        Args:
            max_messages: Max number of messages to return
            
        Returns:
            list: Recent messages with tool call/response pairs preserved
        """
        if len(self.messages) <= max_messages:
            return self.messages.copy()
        
        recent = []
        required_tool_call_ids = set()  
        i = len(self.messages) - 1
        
        # First pass: for each tool response we keep tool_call_id
        while i >= 0 and len(recent) < max_messages:
            msg = self.messages[i]
            msg_dict = msg if isinstance(msg, dict) else self._convert_message_to_dict(msg)
        
            if msg_dict.get("role") == "tool":
                tool_call_id = msg_dict.get("tool_call_id")
                if tool_call_id:
                    required_tool_call_ids.add(tool_call_id)
                    recent.insert(0, msg_dict)
                    i -= 1
                    continue
            
            recent.insert(0, msg_dict)
            i -= 1
        
        # Second pass: for each tool_call_ids, find and include their tool_calls
        if required_tool_call_ids:
            i = len(self.messages) - len(recent) - 1
            while i >= 0:
                msg = self.messages[i]
                msg_dict = msg if isinstance(msg, dict) else self._convert_message_to_dict(msg)
                
                if msg_dict.get("role") == "assistant":
                    tool_calls = msg_dict.get("tool_calls", [])
                    if tool_calls:
                        tool_call_ids = set()
                        for tc in tool_calls:
                            if isinstance(tc, dict):
                                tool_call_ids.add(tc.get("id"))
                            elif hasattr(tc, 'id'):
                                tool_call_ids.add(tc.id)
                        
                        if tool_call_ids & required_tool_call_ids:
                            required_tool_call_ids -= tool_call_ids
                            insert_pos = 0
                            for j, recent_msg in enumerate(recent):
                                if recent_msg.get("role") == "tool":
                                    if recent_msg.get("tool_call_id") in tool_call_ids:
                                        insert_pos = j
                                        break
                            recent.insert(insert_pos, msg_dict)
                            
                            if not required_tool_call_ids:
                                break
                
                i -= 1
        
        return recent

    async def process_query(self, user_query: str) -> str:
        """Process a query using model and available tools with agentic loop"""

        self.messages.append({"role": "user", "content": user_query})
        
        response = await self.session.list_tools()
        available_tools = [{
                "type": "function", #openai convetion
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.inputSchema,
                }
            } for tool in response.tools]

        iteration_count = 0
        max_iterations = 5 
        
        while iteration_count < max_iterations:
            iteration_count += 1
            recent_messages = self._get_recent_messages(self.MAX_MESSAGES)
            messages_payload = [
                {"role": "system", "content": self.SYSTEM_PROMPT}
            ] + recent_messages
            response = await self.openai.chat.completions.create(
                model="openai/gpt-oss-120b",
                messages=messages_payload,
                tools=available_tools, 
                temperature=0.2
            ) 

            response_message = response.choices[0].message
            response_message_dict = self._convert_message_to_dict(response_message)
            
            # Check if the LLM wants to call tools
            if response_message.tool_calls:
                self.messages.append(response_message_dict)  
                tool_calls = list(response_message.tool_calls)
                tasks = []
                for tool_call in tool_calls:
                    tool_name = tool_call.function.name
                    tool_args = json.loads(tool_call.function.arguments)
                    print(f"Running simulation: {tool_name}...", file=sys.stderr)
                    tasks.append(self.session.call_tool(tool_name, tool_args))

                results = await asyncio.gather(*tasks, return_exceptions=True) #important

                for tool_call, result in zip(tool_calls, results):
                    tool_name = tool_call.function.name
                    if isinstance(result, Exception):
                        content_text = f"Tool '{tool_name}' failed with error: {result}"
                    else:
                        try:
                            content_text = result.content[0].text
                        except Exception as e:
                            content_text = f"Tool '{tool_name}' returned an unexpected format: {e}"

                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": tool_name,
                        "content": content_text,
                    })
                    print(f"Tool Result Hidden from UI: {content_text}", file=sys.stderr)
                continue
            else:
                # LLM provided final answer with no tool calls 
                self.messages.append(response_message_dict)
                return response_message.content
        if response_message.content:
            return response_message.content
        else:
            return "I reached the maximum number of reasoning iterations. Please try again or rephrase your question."

    async def chat_loop(self):
        """Run an interactive chat loop"""
        print("\MCP Client started", file=sys.stderr)
        print("Type your queries or 'quit' to exit.", file=sys.stderr)
        while True:
            try : 
                query = input("\nQuery: ").strip()
                if query.lower() == "quit": break
            
                response = await self.process_query(query)
                print(f"\nLLM: {response}", file=sys.stderr)
            except Exception as e:
                print(f"\nError: {str(e)}", file=sys.stderr)

    async def cleanup(self):
        """Clean up resources"""
        await self.exit_stack.aclose()

async def main(): #TERMINAL FALLBACK
    server_path = sys.argv[1] if len(sys.argv) > 1 else "warehouse_mcpserver.py"
    
    client = MCPClient()
    try:
        await client.connect_to_server(server_path)
        await client.chat_loop()
    finally:
        await client.cleanup()

if __name__ == "__main__": 
    import sys
    asyncio.run(main())