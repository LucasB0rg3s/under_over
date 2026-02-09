import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from datetime import datetime

from src.nba_api import get_nba_schedule_cached, get_rotowire_data
from src.process import get_last_n_games_formatted, detect_b2b_travel
from src.math_engine import run_complex_simulation


# ==============================================================================
# 1. CONFIGURAÇÕES E ESTILO
# ==============================================================================
st.set_page_config(page_title="NBA Pro", page_icon="🏀", layout="wide")

st.markdown("""
<style>
    /* Estilo Geral */
    .main { background-color: #0e1117; }
    .stDataFrame {font-family: 'Courier New', monospace;}
    .bet-card {
        background-color: #e9e9e9; 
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
            /* Estilo do Histórico (Terminal Look) */
    .history-container {
        font-family: 'Courier New', monospace;
        background-color: #f2f2f2;
        color: #333333;
        padding: 10px;
        border-radius: 5px;
        margin-bottom: 5px;
        font-size: 0.85em;
        border-left: 4px solid #ccc;
    }
    .hist-header {
        font-weight: bold;
        border-bottom: 1px dashed #999;
        padding-bottom: 2px;
        margin-bottom: 4px;
        display: flex;
        justify-content: space-between;
    }
    .hist-row {
        display: flex;
        justify-content: space-between;
    }
    .hist-starters {
        color: #555;
        font-style: italic;
        margin-top: 2px;
        font-size: 0.9em;
        padding-left: 5px;
    }
    .win-tag { color: green; font-weight: bold; }
    .loss-tag { color: red; font-weight: bold; }
    
    /* Lineups Atuais */
    .lineup-card {
        background-color: #f2f2f2;
        padding: 10px;
        border-radius: 5px;
        font-size: 0.9em;
        border: 1px solid #444;
    }
    .lineup-title { color: #ffa500; font-weight: bold; margin-bottom: 5px;}
</style>
""", unsafe_allow_html=True)

def render_html_history(df, title):
    """Gera o HTML para a lista de jogos com titulares."""
    html = f"<h4>{title}</h4>"
    
    if df.empty: return "Sem dados."
    
    for _, row in df.iterrows():
        rslt_class = "win-tag" if row['Rslt'] == 'W' else "loss-tag"
        
        # Bloco de cada jogo
        html += f"""
<div class='history-container'>
    <div class='hist-header'>
        <span>{row['Date']}</span>
        <span class='{rslt_class}'>{row['Rslt']} ({row['Score']}) {row['Matchup']}</span>
        <span>Total: {row['Tot']} {row['OT']}</span>
    </div>
    <div class='hist-row'>
        <span>Pace: <b>{row['Pace']}</b></span>
        <span>ORtg: <b>{row['ORtg']}</b></span>
        <span>DRtg: <b>{row['DRtg']}</b></span>
    </div>
    <div class='hist-starters'>
        starters: {row['Starters']}
    </div>
</div>
"""
    return html

st.title("🏀 NBA Pro - Suite de Análise (+EV)")

# ==============================================================================
# UI PRINCIPAL
# ==============================================================================

with st.sidebar:
    st.header("1. Configurações")
    selected_date = st.date_input("Data", datetime.now())
    n_games = st.slider("Histórico", 5, 20, 10)
    
    with st.expander("⚙️ Variância da Simulação"):
        std_pace = st.number_input("Std Pace", 2.0, 6.0, 3.5, 0.1)
        std_ortg = st.number_input("Std Eficiência", 5.0, 15.0, 11.0, 0.5)
        sim_config = {'std_pace': std_pace, 'std_ortg': std_ortg}

    st.divider()
    st.subheader("2. Odds (Linhas)")
    
    with st.expander("JOGO COMPLETO", expanded=True):
        l_game_o = st.number_input("Total Over", value=227.5, step=1.0)
        l_game_u = st.number_input("Total Under", value=247.5, step=1.0)
        
    with st.expander("TEMPOS / TIMES"):
        l_h1_o = st.number_input("1º Tempo Over", value=118.5, step=1.0)
        l_h1_u = st.number_input("1º Tempo Under", value=125.5, step=1.0)
        l_q1_o = st.number_input("1º Quarto Over", value=58.5, step=1.0)
        l_q1_u = st.number_input("1º Quarto Under", value=63.5, step=1.0)
        l_tm_a_o = st.number_input("Visitante Over", value=111.5, step=1.0)
        l_tm_a_u = st.number_input("Visitante Under", value=116.5, step=1.0)
        l_tm_h_o = st.number_input("Mandante Over", value=120.5, step=1.0)
        l_tm_h_u = st.number_input("Mandante Under", value=125.5, step=1.0)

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
    # Tenta buscar lineups do Rotowire
    roto_data = get_rotowire_data()

    game_opts = {f"{g['awayTeam']['teamTricode']} @ {g['homeTeam']['teamTricode']}": g for g in games_today}
    selected_label = st.selectbox("Selecione o Confronto:", list(game_opts.keys()))
    
    if selected_label:
        g = game_opts[selected_label]

        #Busca Lineups Específicas
        h_code = g['homeTeam']['teamTricode']
        a_code = g['awayTeam']['teamTricode']
        # Tenta encontrar no dicionário do Roto (pode variar ex: UTH vs UTA)
        # Usamos uma busca simples nas chaves
        cur_lineup = None
        for key in roto_data:
            if h_code in key and a_code in key:
                cur_lineup = roto_data[key]
                break
        
        if st.button("ANALISAR CONFRONTO", type="primary", use_container_width=True):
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
                st.session_state['data'] = {'h': h_df, 'a': a_df, 'res': sim_results, 'info': info, 'lineup': cur_lineup}

        if 'data' in st.session_state:
            d = st.session_state['data']
            res = d['res']

            lineups = d.get('lineup', {})
            

            # Se os dados na memória forem antigos (sem a chave 'analytics'), pedimos para rodar de novo
            if 'analytics' not in res:
                st.warning("⚠️ Dados antigos detectados na memória. Por favor, clique no botão '🚀 ANALISAR CONFRONTO' novamente para atualizar a estrutura.")
                st.stop() # Para a execução aqui para não dar erro
                
            info = d['info']
            an = res['analytics'] # Agora é seguro acessar
            
            ####################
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
            
            # --- LINEUPS ATUAIS ---
            if lineups:
                st.markdown("### 📋 Lineups Prováveis (Rotowire)")
                c_l1, c_l2 = st.columns(2)
                with c_l1:
                    st.markdown(f"<div class='lineup-card'><div class='lineup-title'>{info['home']} (Home)</div>" + "<br>".join(lineups['home_lineup']) + "</div>", unsafe_allow_html=True)
                with c_l2:
                    st.markdown(f"<div class='lineup-card'><div class='lineup-title'>{info['away']} (Away)</div>" + "<br>".join(lineups['away_lineup']) + "</div>", unsafe_allow_html=True)
            
            
            #st.divider()

            ##############
            # --- ABAS ---
            tab_bets, tab_analytics, tab_hist = st.tabs(["💸 BETS", "🔍 DETALHE ESTATÍSTICO", "📜 HISTÓRICO"])
            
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
                    c_a.markdown(f"<div class='bet-card' style='border-left:5px solid {co}'><b>Over {line_over}</b><br>Prob: {prob_over:.1f}%<br><span style='color:#000000'>Min @{min_odd_o:.2f}</span></div>", unsafe_allow_html=True)
                    c_b.markdown(f"<div class='bet-card' style='border-left:5px solid {cu}'><b>Under {line_under}</b><br>Prob: {prob_under:.1f}%<br><span style='color:#000000'>Min @{min_odd_u:.2f}</span></div>", unsafe_allow_html=True)

                c_main, c_sec, c_tm = st.columns(3, border=True)
                with c_main:
                    st.info("🧮 Total pontos")
                    bet_card("Total", res['game']['proj'], lines_config['game_over'], res['game']['over'], lines_config['game_under'], res['game']['under'])
                with c_sec:
                    st.info("⏱️ Total período")
                    bet_card("1st Half", res['h1']['proj'], lines_config['h1_over'], res['h1']['over'], lines_config['h1_under'], res['h1']['under'])
                    bet_card("1st Qtr", res['q1']['proj'], lines_config['q1_over'], res['q1']['over'], lines_config['q1_under'], res['q1']['under'])
                with c_tm:
                    st.info("👕 Total times")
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
                # Renderização HTML personalizada
                c_h1, c_h2 = st.columns(2)            
                # Renderização HTML personalizada
                c_h1, c_h2 = st.columns(2)
                with c_h1:
                    st.markdown(render_html_history(d['h'], f"Histórico {info['home']}"), unsafe_allow_html=True)
                with c_h2:
                    st.markdown(render_html_history(d['a'], f"Histórico {info['away']}"), unsafe_allow_html=True)
