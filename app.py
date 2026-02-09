import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from datetime import datetime

from src.nba_api import get_nba_schedule_cached
from src.process import get_last_n_games_formatted, detect_b2b_travel
from src.math_engine import run_complex_simulation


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