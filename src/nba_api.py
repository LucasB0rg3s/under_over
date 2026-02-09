import streamlit as st
import requests
from bs4 import BeautifulSoup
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

@st.cache_data(ttl=86400)
def fetch_game_boxscore(game_id):
    url = f"https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json"
    session = get_session()
    try:
        r = session.get(url, headers=NBA_API_HEADERS, timeout=3)
        return r.json() if r.status_code == 200 else None
    except: return None

@st.cache_data(ttl=3600)
def get_rotowire_data():
    """Raspa lineups e odds do Rotowire."""
    url = "https://www.rotowire.com/basketball/nba-lineups.php"
    headers = {'User-Agent': 'Mozilla/5.0'}
    session = get_session()
    try:
        response = session.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.content, 'html.parser')
    except Exception: return {}

    games_data = {}
    boxes = soup.find_all('div', class_='lineup__box')
    for box in boxes:
        try:
            visit_abbr = box.find('a', class_='lineup__team is-visit').find('div', class_='lineup__abbr').text.strip()
            home_abbr = box.find('a', class_='lineup__team is-home').find('div', class_='lineup__abbr').text.strip()

            def extract_players(ul_class):
                players = []
                ul = box.find('ul', class_=ul_class)
                if not ul: return []
                for li in ul.find_all('li', class_='lineup__player'):
                    pos_div = li.find('div', class_='lineup__pos')
                    pos = pos_div.text.strip() if pos_div else "?"
                    a_tag = li.find('a')
                    name = a_tag.get('title') if a_tag else "Unknown"
                    inj_span = li.find('span', class_='lineup__inj')
                    inj_status = f"[{inj_span.text.strip()}]" if inj_span else ""
                    players.append(f"**{pos}** {name} {inj_status}")
                return players

            # Chave composta para facilitar busca
            key = f"{visit_abbr}@{home_abbr}" 
            games_data[key] = {
                'matchup': f"{visit_abbr} @ {home_abbr}",
                'away_lineup': extract_players('lineup__list is-visit'),
                'home_lineup': extract_players('lineup__list is-home')
            }
            # Salvar também por time individual para facilitar busca
            games_data[home_abbr] = games_data[key]
            games_data[visit_abbr] = games_data[key]
            
        except AttributeError: continue
    return games_data