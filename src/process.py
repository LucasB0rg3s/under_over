import pandas as pd
import streamlit as st
from datetime import datetime

from src.nba_api import fetch_game_pbp, fetch_game_boxscore

# ==============================================================================
# 3. PROCESSAMENTO AVANÇADO
# ==============================================================================

def calculate_advanced_stats(pbp_json, is_home_team_target):
    try:
        if not pbp_json or 'game' not in pbp_json: return None
        actions = pbp_json['game']['actions']
        if not actions: return None
        
        df = pd.DataFrame(actions)
        max_period = df['period'].max()
        minutes = 48 + ((max_period - 4) * 5) if max_period > 4 else 48
        
        poss_df = df[df['possession'] > 0].copy()
        poss_df['prev_possession'] = poss_df['possession'].shift()
        changes = (poss_df['possession'] != poss_df['prev_possession']).sum()
        team_possessions = changes / 2
        if team_possessions == 0: return None
        pace = (team_possessions / minutes) * 48
        
        final_row = df.iloc[-1]
        score_home = int(final_row['scoreHome'])
        score_away = int(final_row['scoreAway'])
        
        tm_pts = score_home if is_home_team_target else score_away
        opp_pts = score_away if is_home_team_target else score_home
        
        off_rtg = (tm_pts / team_possessions) * 100
        def_rtg = (opp_pts / team_possessions) * 100

        return {
            'TmPts': tm_pts,
            'OppPts': opp_pts,
            'Total': tm_pts + opp_pts,
            'Result': "W" if tm_pts > opp_pts else "L",
            'Pace': round(pace, 1),
            'ORtg': round(off_rtg, 1),
            'DRtg': round(def_rtg, 1),
            'OT': 'OT' if max_period > 4 else '',
            'IsHome': is_home_team_target
        }
    except Exception: return None

def get_last_n_games_formatted(all_schedule, team_id, reference_date, n=15):
    history = []
    games_found = []
    
    for date_entry in all_schedule:
        try:
            entry_date = datetime.strptime(date_entry['gameDate'], '%m/%d/%Y %H:%M:%S').date()
        except: continue
        if entry_date >= reference_date: continue
        
        for game in date_entry['games']:
            if game['gameStatus'] == 3:
                h_id, a_id = game['homeTeam']['teamId'], game['awayTeam']['teamId']
                if team_id in [h_id, a_id]:
                    is_home = (team_id == h_id)
                    games_found.append({
                        'gameId': game['gameId'],
                        'date': entry_date,
                        'is_home': is_home,
                        'opp_code': game['awayTeam']['teamTricode'] if is_home else game['homeTeam']['teamTricode']
                    })
    
    games_found.sort(key=lambda x: x['date'], reverse=True)
    games_found = games_found[:n]
    
    stats_list = []
    my_bar = st.progress(0, text="Lendo histórico...")
    
    for i, game in enumerate(games_found):
        my_bar.progress((i + 1) / len(games_found), text=f"Processando jogo {i+1}...")
        pbp = fetch_game_pbp(game['gameId'])
        box = fetch_game_boxscore(game['gameId'])
        stats = calculate_advanced_stats(pbp, game['is_home'])
        starters = extract_starters_from_box(box, game['is_home'])
        
        if stats:
            matchup_str = f"vs {game['opp_code']}" if game['is_home'] else f"@ {game['opp_code']}"
            stats_list.append({
                'Date': game['date'].strftime('%Y-%m-%d'),
                'Matchup': matchup_str,
                'Rslt': stats['Result'],
                'Score': f"{stats['TmPts']}-{stats['OppPts']}",
                'OT': stats['OT'],
                'Tot': stats['Total'],
                'Pace': stats['Pace'],
                'ORtg': stats['ORtg'],
                'DRtg': stats['DRtg'],
                'Starters': starters,
                'IsHome': stats['IsHome'],
                '_pace_raw': stats['Pace'],
                '_ortg_raw': stats['ORtg'],
                '_drtg_raw': stats['DRtg']
            })
            
    my_bar.empty()
    return pd.DataFrame(stats_list)

def detect_b2b_travel(stats_df, current_date, current_is_home):
    if stats_df.empty: return False, False
    try:
        last_game_date = datetime.strptime(stats_df.iloc[0]['Date'], '%Y-%m-%d').date()
        is_b2b = (current_date - last_game_date).days == 1
        has_travel = False
        if is_b2b:
            last_was_home = stats_df.iloc[0]['IsHome']
            if not last_was_home: has_travel = True # Jogou fora ontem = viajou
            elif last_was_home and not current_is_home: has_travel = True # Casa ontem -> Fora hoje = viajou
            else: has_travel = False # Casa -> Casa = sem viagem
        return is_b2b, has_travel
    except: return False, False

def extract_starters_from_box(box_json, is_home_team):
    """Extrai os 5 titulares do JSON do Boxscore."""
    try:
        if not box_json: return "N/A"
        game = box_json['game']
        players = game['homeTeam']['players'] if is_home_team else game['awayTeam']['players']
        starters = []
        for p in players:
            if p.get('starter') == '1':
                # Formatar nome: L. James
                name_parts = p.get('nameI', p.get('name', 'Unk')).split(' ')
                short_name = f"{name_parts[0][0]}. {name_parts[-1]}" if len(name_parts) > 1 else name_parts[0]
                starters.append(short_name)
        return ", ".join(starters)
    except: return "Dados indisponíveis"