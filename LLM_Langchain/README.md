## Weather Chatbot (LangChain + Streamlit)

This project is a simple web chatbot that answers general questions and, for weather questions, uses real-time data from OpenWeatherMap.

### Features
- Weather-aware answers with current conditions and short forecast
- General Q&A via LLM
- Streamlit chat UI

### Tech stack
- Python, Streamlit
- LangChain (`langchain`, `langchain-openai`)
- OpenWeatherMap API

### 1) Setup
```bash
# From project root
python -m venv .venv
# Windows PowerShell
. .venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

### 2) Configure API keys
Create `.env` in the project root (already scaffolded) and set:
```
OPENAI_API_KEY=sk-your-key
OPENWEATHER_API_KEY=your-openweather-key
```
- Get OpenAI key at: https://platform.openai.com/
- Get OpenWeatherMap key at: https://home.openweathermap.org/api_keys

### 3) Run the app
```bash
streamlit run streamlit_app.py
```
Open the URL Streamlit prints (usually http://localhost:8501).

### 4) How it works (high level)
- `app/weather_tool.py`: calls OpenWeatherMap for current weather and a short forecast summary.
- `app/llm_chain.py`: decides if a query is weather-related, fetches weather when needed, and prompts the LLM with that context.
- `streamlit_app.py`: Streamlit chat UI to interact with the assistant.

### 5) Customization ideas
- Add support for geolocation or ZIP codes
- Support multiple providers (e.g., OpenRouter, Groq) by swapping `get_llm`
- Improve NLU for location/date parsing (Duckling, spaCy, or LLM function-calling)
- Cache weather responses for a few minutes per city to reduce API calls
