# Dashboard – Streamlit (option A retenue)

```bash
pip install -r frontend/requirements-python.txt
API_BASE_URL=http://localhost:8000 streamlit run frontend/app.py
```

- **Indicateurs** : véhicules, disponibles, batterie moyenne, critiques (< 20 %), désactivés, réservés, autonomie moyenne, horodatage du snapshot ; météo et date de dernière ingestion réussie.
- **Graphiques** (Plotly) : répartition des niveaux de batterie, distribution des autonomies, évolution de la batterie moyenne, évolution du nombre de critiques, répartition des statuts, véhicules par niveau de batterie, véhicules par type.
- **Carte** (Folium) : véhicules colorés selon la batterie (rouge < 20 %, orange 20–40 %, vert ≥ 40 %), fiche de détail au clic.
- **Filtres** : seuil de batterie, bouton « Uniquement batterie < 20 % », autonomie, disponibilité, type de véhicule, période de l'historique.
- **Actualisation** : automatique (15 s à 5 min, `st.fragment(run_every=…)`) ou bouton « Rafraîchir maintenant ».

Toutes les données viennent de l'API (`frontend/api_client.py`) ; rien n'est codé en dur.
