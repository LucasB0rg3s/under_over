import streamlit as st
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


# ==============================================================================
# 2. CORE: REDE
# ==============================================================================

NBA_API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nba.com/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Origin": "https://www.nba.com",
    "Connection": "keep-alive",
}

@st.cache_resource
def get_session():
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=0.5, status_forcelist=[500, 502, 503, 504])
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session

@st.cache_data(ttl=86400)
def fetch_game_pbp(game_id):
    url = f"https://cdn.nba.com/static/json/liveData/playbyplay/playbyplay_{game_id}.json"
    session = get_session()
    try:
        r = session.get(url, headers=NBA_API_HEADERS, timeout=3)
        return r.json() if r.status_code == 200 else None
    except: return None

@st.cache_data(ttl=3600)
def get_nba_schedule_cached():
    url = 'https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json'
    session = get_session()
    try:
        r = session.get(url, headers=NBA_API_HEADERS, timeout=10)
        return r.json()["leagueSchedule"]["gameDates"]
    except: return []