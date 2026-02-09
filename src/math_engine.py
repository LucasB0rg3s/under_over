import numpy as np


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
