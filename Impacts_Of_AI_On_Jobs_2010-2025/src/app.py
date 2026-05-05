import pandas as pd
import numpy as np
from flask import Flask, render_template, jsonify, request

app = Flask(__name__)

# ---------------------------------------------------------------------
# Data loading and preparation
# ---------------------------------------------------------------------
df = pd.read_csv("ai_impact_jobs_2010_2025.csv")
df.dropna(inplace=True)

if df['ai_mentioned'].dtype == 'object':
    df['ai_mentioned'] = df['ai_mentioned'].map({'Yes': True, 'No': False})
df['posting_year'] = df['posting_year'].astype(int)

# ---------------------------------------------------------------------
# Global before/after 2018 comparison
# ---------------------------------------------------------------------
before_2018 = df[df['posting_year'] < 2018]
after_2018  = df[df['posting_year'] >= 2018]
comparison_global = {
    'total_before_2018': int(before_2018.shape[0]),
    'ai_before_2018': int(before_2018['ai_mentioned'].sum()),
    'total_after_2018': int(after_2018.shape[0]),
    'ai_after_2018': int(after_2018['ai_mentioned'].sum()),
    'ai_pct_before': round(before_2018['ai_mentioned'].mean() * 100, 2) if before_2018.shape[0] > 0 else 0,
    'ai_pct_after': round(after_2018['ai_mentioned'].mean() * 100, 2) if after_2018.shape[0] > 0 else 0
}

# ---------------------------------------------------------------------
# Global static aggregations (not filtered)
# ---------------------------------------------------------------------
industry_agg = df.groupby('industry').agg(
    ai_adoption=('ai_mentioned', 'mean'),
    total_jobs=('ai_mentioned', 'count'),
    ai_jobs=('ai_mentioned', 'sum'),
    avg_salary=('salary_usd', 'mean'),
    avg_automation_risk=('automation_risk_score', 'mean')
).reset_index()
industry_agg['ai_adoption_pct'] = round(industry_agg['ai_adoption'] * 100, 1)
gj
# Displacement risk categories
df['displacement_category'] = pd.cut(df['ai_job_displacement_risk'].map(
    {'Low': 0, 'Medium': 1, 'High': 2}), bins=[-0.1, 0.1, 1.1, 2.1], labels=['Low', 'Medium', 'High'])
risk_counts = df['displacement_category'].value_counts().reset_index()
risk_counts.columns = ['risk_level', 'count']

# Reskilling distribution
reskilling_counts = df['reskilling_required'].value_counts().reset_index()
reskilling_counts.columns = ['reskilling', 'count']

# Top job titles with highest AI adoption (global, minimum 30 samples)
job_agg = df.groupby('job_title').agg(
    ai_adoption=('ai_mentioned', 'mean'),
    count=('ai_mentioned', 'count')
).reset_index()
top_jobs = job_agg[job_agg['count'] >= 30].nlargest(10, 'ai_adoption')
top_jobs['ai_adoption_pct'] = round(top_jobs['ai_adoption'] * 100, 1)

# Future score calculation (based on AI adoption growth over years)
def calc_slope(grp):
    if len(grp) < 2:
        return 0.0
    x = grp['posting_year']
    y = grp['ai_mentioned'].astype(float)
    slope, _ = np.polyfit(x, y, 1)
    return slope

industry_growth = df.groupby('industry').apply(calc_slope).reset_index(name='growth_slope')
future_df = industry_agg.merge(industry_growth, on='industry')
future_df['future_score'] = future_df['growth_slope'] * 1000 + future_df['ai_adoption']
best_future = future_df.nlargest(3, 'future_score')[
    ['industry', 'future_score', 'ai_adoption_pct']
]

# ---------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------
@app.route('/')
def index():
    return render_template('index.html',
                           years=sorted(df['posting_year'].unique()),
                           industries=sorted(df['industry'].unique()))

@app.route('/api/summary')
def summary():
    year_from = request.args.get('year_from', 2010, type=int)
    year_to   = request.args.get('year_to', 2025, type=int)
    industry  = request.args.get('industry', 'All')

    filtered = df[(df['posting_year'] >= year_from) & (df['posting_year'] <= year_to)]
    if industry != 'All':
        filtered = filtered[filtered['industry'] == industry]

    total = int(filtered.shape[0])
    if total == 0:
        return jsonify({
            'total_jobs': 0, 'ai_jobs': 0, 'non_ai_jobs': 0,
            'ai_adoption_pct': 0.0, 'avg_salary': 0.0,
            'avg_automation_risk': 0.0, 'reskilling_pct': 0.0,
            'comparison': comparison_global
        })

    ai_jobs = int(filtered['ai_mentioned'].sum())
    return jsonify({
        'total_jobs': total,
        'ai_jobs': ai_jobs,
        'non_ai_jobs': total - ai_jobs,
        'ai_adoption_pct': round((ai_jobs / total) * 100, 2),
        'avg_salary': round(filtered['salary_usd'].mean(), 2),
        'avg_automation_risk': round(filtered['automation_risk_score'].mean(), 2),
        'reskilling_pct': round(filtered['reskilling_required'].mean() * 100, 2),
        'comparison': comparison_global
    })

@app.route('/api/trend')
def trend():
    year_from = request.args.get('year_from', 2010, type=int)
    year_to   = request.args.get('year_to', 2025, type=int)
    industry  = request.args.get('industry', 'All')

    filtered = df[(df['posting_year'] >= year_from) & (df['posting_year'] <= year_to)]
    if industry != 'All':
        filtered = filtered[filtered['industry'] == industry]

    yearly_all = filtered.groupby('posting_year').size().reset_index(name='total_jobs')
    yearly_ai  = filtered[filtered['ai_mentioned']].groupby('posting_year').size().reset_index(name='ai_jobs')
    merged = yearly_all.merge(yearly_ai, on='posting_year', how='left').fillna(0)
    merged['ai_jobs'] = merged['ai_jobs'].astype(int)
    merged['non_ai_jobs'] = merged['total_jobs'] - merged['ai_jobs']
    merged['ai_proportion'] = merged['ai_jobs'] / merged['total_jobs']
    return jsonify(merged.to_dict(orient='records'))

@app.route('/api/industry')
def industry_data():
    top_n = request.args.get('top', 12, type=int)
    data = industry_agg.nlargest(top_n, 'ai_adoption')[
        ['industry', 'ai_adoption_pct', 'total_jobs', 'ai_jobs', 'avg_salary', 'avg_automation_risk']
    ]
    return jsonify(data.to_dict(orient='records'))

@app.route('/api/displacement_risk')
def displacement_risk():
    return jsonify(risk_counts.to_dict(orient='records'))

@app.route('/api/reskilling')
def reskilling():
    return jsonify(reskilling_counts.to_dict(orient='records'))

@app.route('/api/job_titles')
def job_titles():
    return jsonify(top_jobs[['job_title', 'ai_adoption_pct', 'count']].to_dict(orient='records'))

@app.route('/api/best_future')
def best_future_endpoint():
    return jsonify(best_future.to_dict(orient='records'))

if __name__ == '__main__':
    app.run(debug=True)