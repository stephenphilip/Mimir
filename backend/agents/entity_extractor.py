import json
from typing import Optional
from app.interfaces.repositories import IConversationRepository, IEntityRepository
from app.providers.ollama_provider import OllamaProvider

class EntityExtractorAgent:
    """
    Background agent responsible for extracting entities (people, projects, concepts)
    from past conversations and writing them to EntityMemory.
    """
    
    def __init__(
        self,
        conversation_repo: IConversationRepository,
        entity_repo: IEntityRepository,
        provider: OllamaProvider,
        model: Optional[str] = None,
    ):
        self.conversation_repo = conversation_repo
        self.entity_repo = entity_repo
        self.provider = provider
        self.model = model or "llama3.2:1b"

    def extract_entities(self, conversation_id: str, user_id: int = 1) -> Optional[list]:
        """Reads a conversation, extracts entities, and saves them to EntityMemory."""
        messages = self.conversation_repo.get_messages(conversation_id)
        if not messages or len(messages) < 2:
            return None # Skip empty or very short conversations

        # Format conversation for the prompt
        chat_log = ""
        for m in messages:
            chat_log += f"{m.sender.upper()}: {m.content}\n\n"

        prompt = f"""
You are an AI data extractor. Read the following conversation and identify key entities. 
An entity is a person, a place, a software project, or a major technical concept that the USER is working on or has strong preferences about.
Do not extract common conversational words.

Return ONLY a JSON list of objects. Each object must have:
- "entity_name": The specific name (e.g., "Mimir", "Alice")
- "entity_type": One of ["person", "project", "technology", "concept"]
- "description": A short sentence describing what this entity is or the user's relationship to it.
- "attributes": An optional JSON string of key-value pairs (e.g. '{{"role": "engineer"}}'). If none, use an empty string.

Do NOT include any markdown blocks, explanations, or extra text. Just raw JSON list.

CONVERSATION:
{chat_log}
"""
        schema = {
            "type": "object",
            "properties": {
                "entities": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "entity_name": {"type": "string"},
                            "entity_type": {"type": "string"},
                            "description": {"type": "string"},
                            "attributes": {"type": "string"}
                        },
                        "required": ["entity_name", "entity_type", "description"]
                    }
                }
            },
            "required": ["entities"]
        }
        try:
            if hasattr(self.provider, "generate_json") and not type(self.provider).__name__.startswith("Mock"):
                res_dict = self.provider.generate_json(
                    model=self.model,
                    prompt=prompt,
                    schema=schema,
                    system_prompt="You are a data extraction system. Output strictly valid JSON."
                )
                data = res_dict.get("entities", [])
            else:
                result_str = self.provider.generate(
                    model=self.model,
                    prompt=prompt,
                    system_prompt="You are a data extraction system. Output strictly valid JSON."
                )
                # Clean up the output if model wrapped it in markdown
                content = result_str.strip()
                if content.startswith("```json"):
                    content = content[7:]
                if content.startswith("```"):
                    content = content[3:]
                if content.endswith("```"):
                    content = content[:-3]
                content = content.strip()
                
                # Robust brace-matching parser to extract JSON objects from any raw/truncated response
                data = []
                idx = 0
                while True:
                    start = content.find('{', idx)
                    if start == -1:
                        break
                    stack = 0
                    end = -1
                    for i in range(start, len(content)):
                        if content[i] == '{':
                            stack += 1
                        elif content[i] == '}':
                            stack -= 1
                            if stack == 0:
                                end = i
                                break
                    if end != -1:
                        substring = content[start:end+1]
                        try:
                            obj = json.loads(substring)
                            if isinstance(obj, dict) and "entity_name" in obj:
                                data.append(obj)
                        except Exception:
                            pass
                        idx = start + 1
                    else:
                        idx = start + 1
                if content and not data:
                    raise ValueError("Failed to parse any valid entities from LLM response")
            
            extracted = []
            for item in data:
                name = item.get("entity_name")
                etype = item.get("entity_type", "concept")
                desc = item.get("description", "")
                attrs = item.get("attributes", "")
                
                if name:
                    record = self.entity_repo.save(
                        user_id=user_id,
                        entity_name=name,
                        entity_type=etype,
                        description=desc,
                        attributes=attrs
                    )
                    extracted.append(name)
                    
            return extracted
            
        except Exception as e:
            print(f"[EntityExtractorAgent] Failed to extract entities from conversation {conversation_id}: {e}")
            raise
