import streamlit as st
import requests
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from datetime import datetime


# ==============================================================================
# 1. CONFIGURAÇÕES E ESTILO
# ==============================================================================
st.set_page_config(page_title="NBA Pro Simulator V7", page_icon="🏀", layout="wide")

st.markdown("""
<style>
    .stDataFrame {font-family: 'Courier New', monospace;}
    .bet-card {
        background-color: #1e1e1e; 
        padding: 15px; 
        border-radius: 8px; 
        margin-bottom: 10px;
        border-left: 5px solid #444;
    }
    .stat-box {
        background-color: #262730;
        padding: 10px;
        border-radius: 5px;
        text-align: center;
        border: 1px solid #3b3b3b;
    }
    h4 { color: #e0e0e0; }
</style>
""", unsafe_allow_html=True)

st.title("🏀 NBA Pro - Suite de Análise (+EV)")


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
        stats = calculate_advanced_stats(pbp, game['is_home'])
        
        if stats:
            matchup_str = f"vs {game['opp_code']}" if game['is_home'] else f"@ {game['opp_code']}"
            stats_list.append({
                'Date': game['date'].strftime('%Y-%m-%d'),
                'Matchup': matchup_str,
                'Rslt': stats['Result'],
                'Tm': stats['TmPts'],
                'Opp': stats['OppPts'],
                'Tot': stats['Total'],
                'Pace': stats['Pace'],
                'ORtg': stats['ORtg'],
                'DRtg': stats['DRtg'],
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

# ==============================================================================
# 4. MATH ENGINE (WINSORIZATION + PESOS + SIMULAÇÃO)
# ==============================================================================

def handle_outliers(data):
    """Winsorization (IQR Method) para reduzir impacto de Blowouts."""
    if len(data) < 4: return data
    arr = np.array(data)
    q1 = np.percentile(arr, 25)
    q3 = np.percentile(arr, 75)
    iqr = q3 - q1
    lower = q1 - (1.5 * iqr)
    upper = q3 + (1.5 * iqr)
    return np.clip(arr, lower, upper)

def get_weighted_stats(data):
    """Retorna média ponderada e estatísticas descritivas."""
    if len(data) == 0: return 0, 0, 0, 0
    
    clean_data = handle_outliers(data)
    
    weights = []
    for i in range(len(clean_data)):
        if i < 3: weights.append(5.0)
        elif i < 6: weights.append(3.0)
        else: weights.append(2.0)
    w = np.array(weights[:len(clean_data)])
    w = w / w.sum()
    
    mean_val = np.sum(clean_data * w)
    
    # Stats descritivas do dado original (sem filtro) para visualização
    raw_arr = np.array(data)
    return mean_val, np.min(raw_arr), np.max(raw_arr), np.std(raw_arr)

def calculate_hca_from_history(df, is_target_home):
    if df.empty: return 0.0
    overall = df['_ortg_raw'].mean()
    split_df = df[df['IsHome'] == is_target_home]
    if len(split_df) < 2: return 0.0
    split_avg = split_df['_ortg_raw'].mean()
    diff = split_avg - overall
    return max(min(diff, 6.0), -6.0)

def run_complex_simulation(h_df, a_df, info, lines_config, sim_config):
    SIMS = 10000
    
    # 1. Inputs Calculados
    pace_h, pace_h_min, pace_h_max, pace_h_std = get_weighted_stats(h_df['_pace_raw'])
    ortg_h, ortg_h_min, ortg_h_max, ortg_h_std = get_weighted_stats(h_df['_ortg_raw'])
    drtg_h, drtg_h_min, drtg_h_max, drtg_h_std = get_weighted_stats(h_df['_drtg_raw'])
    
    pace_a, pace_a_min, pace_a_max, pace_a_std = get_weighted_stats(a_df['_pace_raw'])
    ortg_a, ortg_a_min, ortg_a_max, ortg_a_std = get_weighted_stats(a_df['_ortg_raw'])
    drtg_a, drtg_a_min, drtg_a_max, drtg_a_std = get_weighted_stats(a_df['_drtg_raw'])
    
    # 2. HCA Real
    h_hca = calculate_hca_from_history(h_df, True)
    a_hca = calculate_hca_from_history(a_df, False)
    
    ortg_h_adj = ortg_h + h_hca
    ortg_a_adj = ortg_a + a_hca
    
    # 3. B2B / Travel
    if info['home_b2b']:
        penalty = 4.0 if info['home_travel'] else 2.0
        ortg_h_adj -= penalty
        pace_h *= 0.98
    if info['away_b2b']:
        penalty = 5.0 if info['away_travel'] else 2.5
        ortg_a_adj -= penalty
        pace_a *= 0.97
        
    # 4. Pace Projection (Defesa dita o ritmo)
    def_gap = drtg_h - drtg_a
    if abs(def_gap) > 4.0:
        if drtg_h < drtg_a: w_ph, w_pa = 0.65, 0.35
        else: w_ph, w_pa = 0.35, 0.65
    else:
        if pace_h > pace_a: w_ph, w_pa = 0.60, 0.40
        else: w_ph, w_pa = 0.40, 0.60
        
    proj_pace = (pace_h * w_ph) + (pace_a * w_pa)
    
    # 5. Efficiency Mismatch (Gap > 5)
    def calc_mismatch(off, deff):
        gap = off - deff
        if gap > 5.0: return 0.65, 0.35
        elif gap < -5.0: return 0.35, 0.65
        else: return 0.50, 0.50
        
    w_off_h, w_def_a = calc_mismatch(ortg_h_adj, drtg_a)
    proj_eff_h = (ortg_h_adj * w_off_h) + (drtg_a * w_def_a)
    
    w_off_a, w_def_h = calc_mismatch(ortg_a_adj, drtg_h)
    proj_eff_a = (ortg_a_adj * w_off_a) + (drtg_h * w_def_h)
    
    # 6. Monte Carlo
    pace_sims = np.random.normal(proj_pace, sim_config['std_pace'], SIMS)
    eff_h_sims = np.random.normal(proj_eff_h, sim_config['std_ortg'], SIMS)
    eff_a_sims = np.random.normal(proj_eff_a, sim_config['std_ortg'], SIMS)
    
    score_h = (pace_sims / 100) * eff_h_sims
    score_a = (pace_sims / 100) * eff_a_sims
    total_pts = score_h + score_a
    
    # Derivações
    q1_total = total_pts * np.random.normal(0.255, 0.02, SIMS) 
    h1_total = total_pts * np.random.normal(0.510, 0.03, SIMS)
    
    results = {}
    
    def calc_probs(arr, lo, lu):
        return np.mean(arr > lo)*100, np.mean(arr < lu)*100, np.mean(arr)

    go, gu, g_avg = calc_probs(total_pts, lines_config['game_over'], lines_config['game_under'])
    results['game'] = {'over': go, 'under': gu, 'proj': g_avg}
    
    h1o, h1u, h1_avg = calc_probs(h1_total, lines_config['h1_over'], lines_config['h1_under'])
    results['h1'] = {'over': h1o, 'under': h1u, 'proj': h1_avg}
    
    q1o, q1u, q1_avg = calc_probs(q1_total, lines_config['q1_over'], lines_config['q1_under'])
    results['q1'] = {'over': q1o, 'under': q1u, 'proj': q1_avg}
    
    tho, thu, th_avg = calc_probs(score_h, lines_config['home_over'], lines_config['home_under'])
    tao, tau, ta_avg = calc_probs(score_a, lines_config['away_over'], lines_config['away_under'])
    results['home'] = {'over': tho, 'under': thu, 'proj': th_avg}
    results['away'] = {'over': tao, 'under': tau, 'proj': ta_avg}
    
    # DADOS PARA O DASHBOARD (EXPOSIÇÃO)
    results['analytics'] = {
        'home': {
            'pace': pace_h, 'pace_min': pace_h_min, 'pace_max': pace_h_max, 'pace_std': pace_h_std,
            'ortg': ortg_h, 'ortg_min': ortg_h_min, 'ortg_max': ortg_h_max, 'ortg_std': ortg_h_std,
            'drtg': drtg_h, 'drtg_min': drtg_h_min, 'drtg_max': drtg_h_max, 'drtg_std': drtg_h_std,
            'hca': h_hca
        },
        'away': {
            'pace': pace_a, 'pace_min': pace_a_min, 'pace_max': pace_a_max, 'pace_std': pace_a_std,
            'ortg': ortg_a, 'ortg_min': ortg_a_min, 'ortg_max': ortg_a_max, 'ortg_std': ortg_a_std,
            'drtg': drtg_a, 'drtg_min': drtg_a_min, 'drtg_max': drtg_a_max, 'drtg_std': drtg_a_std,
            'hca': a_hca
        },
        'proj': {
            'pace': proj_pace,
            'eff_h': proj_eff_h,
            'eff_a': proj_eff_a,
            'w_off_h': w_off_h,
            'w_off_a': w_off_a
        }
    }
    
    return results

# ==============================================================================
# 5. UI PRINCIPAL
# ==============================================================================

with st.sidebar:
    st.header("1. Configurações")
    selected_date = st.date_input("Data", datetime.now())
    n_games = st.slider("Histórico", 10, 30, 15)
    
    with st.expander("⚙️ Variância da Simulação"):
        std_pace = st.number_input("Std Pace", 2.0, 6.0, 3.5, 0.1)
        std_ortg = st.number_input("Std Eficiência", 5.0, 15.0, 11.0, 0.5)
        sim_config = {'std_pace': std_pace, 'std_ortg': std_ortg}

    st.divider()
    st.subheader("2. Odds (Linhas)")
    
    with st.expander("JOGO COMPLETO", expanded=True):
        l_game_o = st.number_input("Total Over", value=227.5)
        l_game_u = st.number_input("Total Under", value=247.5)
        
    with st.expander("TEMPOS / TIMES"):
        l_h1_o = st.number_input("1º Tempo Over", value=118.5)
        l_h1_u = st.number_input("1º Tempo Under", value=125.5)
        l_q1_o = st.number_input("1º Quarto Over", value=58.5)
        l_q1_u = st.number_input("1º Quarto Under", value=63.5)
        l_tm_a_o = st.number_input("Visitante Over", value=111.5)
        l_tm_a_u = st.number_input("Visitante Under", value=116.5)
        l_tm_h_o = st.number_input("Mandante Over", value=120.5)
        l_tm_h_u = st.number_input("Mandante Under", value=125.5)

    lines_config = {
        'game_over': l_game_o, 'game_under': l_game_u,
        'h1_over': l_h1_o, 'h1_under': l_h1_u,
        'q1_over': l_q1_o, 'q1_under': l_q1_u,
        'away_over': l_tm_a_o, 'away_under': l_tm_a_u,
        'home_over': l_tm_h_o, 'home_under': l_tm_h_u
    }

schedule = get_nba_schedule_cached()
games_today = []

for entry in schedule:
    try:
        if datetime.strptime(entry['gameDate'], '%m/%d/%Y %H:%M:%S').date() == selected_date:
            games_today = entry['games']
            break
    except: pass

if not games_today:
    st.warning(f"Sem jogos em {selected_date}")
else:
    game_opts = {f"{g['awayTeam']['teamTricode']} @ {g['homeTeam']['teamTricode']}": g for g in games_today}
    selected_label = st.selectbox("Selecione o Confronto:", list(game_opts.keys()))
    
    if selected_label:
        g = game_opts[selected_label]
        
        if st.button("🚀 ANALISAR CONFRONTO COMPLETO", type="primary", use_container_width=True):
            with st.spinner("Processando histórico, viagens e matchups..."):
                h_df = get_last_n_games_formatted(schedule, g['homeTeam']['teamId'], selected_date, n_games)
                a_df = get_last_n_games_formatted(schedule, g['awayTeam']['teamId'], selected_date, n_games)
                
                h_b2b, h_trv = detect_b2b_travel(h_df, selected_date, True)
                a_b2b, a_trv = detect_b2b_travel(a_df, selected_date, False)
                
                info = {
                    'home': g['homeTeam']['teamTricode'],
                    'away': g['awayTeam']['teamTricode'],
                    'home_b2b': h_b2b, 'home_travel': h_trv,
                    'away_b2b': a_b2b, 'away_travel': a_trv
                }
                
                sim_results = run_complex_simulation(h_df, a_df, info, lines_config, sim_config)
                st.session_state['data'] = {'h': h_df, 'a': a_df, 'res': sim_results, 'info': info}

        if 'data' in st.session_state:
            d = st.session_state['data']
            res = d['res']
            
            # --- CORREÇÃO DO ERRO (Validação de Versão) ---
            # Se os dados na memória forem antigos (sem a chave 'analytics'), pedimos para rodar de novo
            if 'analytics' not in res:
                st.warning("⚠️ Dados antigos detectados na memória. Por favor, clique no botão '🚀 ANALISAR CONFRONTO' novamente para atualizar a estrutura.")
                st.stop() # Para a execução aqui para não dar erro
                
            info = d['info']
            an = res['analytics'] # Agora é seguro acessar
            
            # --- INFO PANEL ---
            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"### 🏠 {info['home']}")
                if info['home_b2b']: st.error(f"⚠️ B2B (Viajou: {'Sim' if info['home_travel'] else 'Não'})")
                else: st.success("✅ Descansado")
            with c2:
                st.markdown(f"### ✈️ {info['away']}")
                if info['away_b2b']: st.error(f"⚠️ B2B (Viajou: {'Sim' if info['away_travel'] else 'Não'})")
                else: st.success("✅ Descansado")
            
            st.divider()

            # --- ABAS ---
            tab_bets, tab_analytics, tab_hist = st.tabs(["💰 VALUE BETS", "🔍 DETALHE ESTATÍSTICO", "📜 HISTÓRICO"])
            
            with tab_bets:
                st.subheader(f"Placar Projetado: {info['away']} {int(res['away']['proj'])} x {int(res['home']['proj'])} {info['home']}")
                
                def bet_card(title, proj, line_over, prob_over, line_under, prob_under):
                    st.markdown(f"#### {title} <span style='font-size:0.8em;color:gray'>(Proj: {proj:.1f})</span>", unsafe_allow_html=True)
                    min_odd_o = 100/prob_over if prob_over > 0 else 99
                    min_odd_u = 100/prob_under if prob_under > 0 else 99
                    
                    co = "green" if prob_over > 56 else "red" if prob_over < 44 else "gray"
                    cu = "green" if prob_under > 56 else "red" if prob_under < 44 else "gray"
                    
                    c_a, c_b = st.columns(2)
                    # Ajuste de HTML/CSS para o card
                    c_a.markdown(f"<div class='bet-card' style='border-left:5px solid {co}'><b>Over {line_over}</b><br>Prob: {prob_over:.1f}%<br><span style='color:#ffd700'>Min @{min_odd_o:.2f}</span></div>", unsafe_allow_html=True)
                    c_b.markdown(f"<div class='bet-card' style='border-left:5px solid {cu}'><b>Under {line_under}</b><br>Prob: {prob_under:.1f}%<br><span style='color:#ffd700'>Min @{min_odd_u:.2f}</span></div>", unsafe_allow_html=True)

                c_main, c_sec, c_tm = st.columns(3)
                with c_main:
                    st.info("🔥 GAME TOTAL")
                    bet_card("Total", res['game']['proj'], lines_config['game_over'], res['game']['over'], lines_config['game_under'], res['game']['under'])
                with c_sec:
                    st.warning("⏱️ PERIODS")
                    bet_card("1st Half", res['h1']['proj'], lines_config['h1_over'], res['h1']['over'], lines_config['h1_under'], res['h1']['under'])
                    bet_card("1st Qtr", res['q1']['proj'], lines_config['q1_over'], res['q1']['over'], lines_config['q1_under'], res['q1']['under'])
                with c_tm:
                    st.success("👕 TEAM TOTALS")
                    bet_card(f"{info['away']}", res['away']['proj'], lines_config['away_over'], res['away']['over'], lines_config['away_under'], res['away']['under'])
                    bet_card(f"{info['home']}", res['home']['proj'], lines_config['home_over'], res['home']['over'], lines_config['home_under'], res['home']['under'])

            with tab_analytics:
                st.markdown("### 🧠 Diagnóstico do Modelo")
                
                # PACE ANALYSIS
                st.markdown("#### 1. Análise de Ritmo (Pace)")
                col_p1, col_p2, col_p3 = st.columns(3)
                with col_p1:
                    st.metric("Pace Mandante (Média)", f"{an['home']['pace']:.1f}", f"Min/Max: {an['home']['pace_min']:.0f}-{an['home']['pace_max']:.0f}")
                    st.caption(f"Desvio Padrão: {an['home']['pace_std']:.2f}")
                with col_p2:
                    st.metric("Pace Visitante (Média)", f"{an['away']['pace']:.1f}", f"Min/Max: {an['away']['pace_min']:.0f}-{an['away']['pace_max']:.0f}")
                    st.caption(f"Desvio Padrão: {an['away']['pace_std']:.2f}")
                with col_p3:
                    st.metric("PACE PROJETADO", f"{an['proj']['pace']:.1f}")
                    st.info("O pace é ajustado pela força das defesas.")

                st.divider()
                
                # EFFICIENCY ANALYSIS
                st.markdown("#### 2. Análise de Eficiência (ORtg vs DRtg)")
                
                def show_stats_row(team, role, stats_dict, hca_val):
                    st.markdown(f"**{team} ({role})** | HCA Real: {hca_val:+.1f}")
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("ORtg (Ataque)", f"{stats_dict['ortg']:.1f}")
                    c2.metric("Teto Ataque", f"{stats_dict['ortg_max']:.1f}")
                    c3.metric("DRtg (Defesa)", f"{stats_dict['drtg']:.1f}")
                    c4.metric("Piso Defesa", f"{stats_dict['drtg_min']:.1f}")
                
                show_stats_row(info['home'], "Home", an['home'], an['home']['hca'])
                show_stats_row(info['away'], "Away", an['away'], an['away']['hca'])
                
                st.markdown("---")
                st.markdown("#### 3. Pesos de Mismatch Aplicados")
                c_w1, c_w2 = st.columns(2)
                c_w1.metric(f"Peso Ataque {info['home']}", f"{an['proj']['w_off_h']*100:.0f}%", help="Se > 50%, o ataque dominou a defesa adversária na simulação.")
                c_w2.metric(f"Peso Ataque {info['away']}", f"{an['proj']['w_off_a']*100:.0f}%", help="Se < 50%, a defesa adversária anulou este ataque.")

            with tab_hist:
                # Corrigindo o warning de use_container_width aqui
                def style_history(df): return df[['Date', 'Matchup', 'Rslt', 'Tm', 'Opp', 'Tot', 'Pace', 'ORtg', 'DRtg']]
                c1, c2 = st.columns(2)
                with c1: st.dataframe(style_history(d['a']), hide_index=True) # removido use_container_width redundante se der aviso
                with c2: st.dataframe(style_history(d['h']), hide_index=True)