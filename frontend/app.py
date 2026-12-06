"""Tableau de bord métier Streamlit — Real-Time Urban Mobility Intelligence.

Lancement : streamlit run frontend/app.py  (API_BASE_URL pointe vers l'API FastAPI)
Toutes les données affichées proviennent de l'API ; rien n'est codé en dur.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import folium  # noqa: E402
import plotly.express as px  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from frontend import dashboard_utils as du  # noqa: E402
from frontend.api_client import ApiError, MobilityApi  # noqa: E402
from mobility_core import rules  # noqa: E402

PARIS_CENTER = (48.8566, 2.3522)
MAX_MARKERS = 3000
RANGE_SLIDER_MAX = 80.0
CACHE_TTL = 15

st.set_page_config(page_title="Mobilité urbaine — Dott Paris", page_icon="🛴", layout="wide")


@st.cache_resource
def get_api() -> MobilityApi:
    return MobilityApi()


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_data(filters_key: tuple, start: str | None, end: str | None) -> dict[str, Any]:
    api, filters = get_api(), dict(filters_key)
    return {
        "kpis": api.kpis(filters),
        "vehicles": api.vehicles(filters),
        "battery": api.battery_distribution(filters),
        "range": api.range_distribution(filters),
        "status": api.status_distribution(filters),
        "levels": api.battery_levels(filters),
        "types": api.type_distribution(filters),
        "history": api.history(start, end),
        "weather": api.weather(),
        "ingestion": api.ingestion(),
    }


@st.cache_data(ttl=300, show_spinner=False)
def load_vehicle_types() -> list[str]:
    return get_api().vehicle_types()


def sidebar() -> tuple[dict[str, Any], str, bool, int]:
    st.sidebar.title("🛴 Filtres")
    critical_only = st.sidebar.toggle("Uniquement batterie < 20 %", key="critical_only")
    battery = st.sidebar.slider("Batterie (%)", 0, 100, (0, 100), step=5, disabled=critical_only)
    range_km = st.sidebar.slider("Autonomie (km)", 0.0, RANGE_SLIDER_MAX, (0.0, RANGE_SLIDER_MAX), step=1.0)
    availability = st.sidebar.radio("Disponibilité", list(du.AVAILABILITY_CHOICES), horizontal=True)
    try:
        types = load_vehicle_types()
    except ApiError:
        types = []
    vehicle_type = st.sidebar.selectbox("Type de véhicule", ["Tous", *types])
    period = st.sidebar.selectbox("Période (évolutions)", list(du.PERIOD_CHOICES), index=2)

    st.sidebar.divider()
    st.sidebar.subheader("Actualisation")
    auto = st.sidebar.toggle("Rafraîchissement automatique", value=True)
    interval = st.sidebar.select_slider("Intervalle (s)", options=[15, 30, 60, 120, 300], value=60, disabled=not auto)
    if st.sidebar.button("🔄 Rafraîchir maintenant", use_container_width=True):
        load_data.clear()
    filters = du.build_filters(battery, range_km, RANGE_SLIDER_MAX, availability, vehicle_type, critical_only)
    return filters, period, auto, interval


def render_header(data: dict[str, Any]) -> None:
    ingestion, weather = data["ingestion"], data["weather"]
    left, right = st.columns([3, 2])
    with left:
        st.title("Real-Time Urban Mobility Intelligence")
        st.caption("Flotte Dott en libre-service à Paris — données GBFS enrichies par Open-Meteo")
    with right:
        if ingestion:
            st.metric("Dernière ingestion réussie", du.format_local(ingestion.get("last_successful_ingestion")))
            if ingestion["status"] != "success":
                st.warning(f"Dernière collecte : {ingestion['status']} — {ingestion.get('error') or ''}")
        else:
            st.info("Aucune ingestion enregistrée pour le moment.")
    if weather:
        cols = st.columns(4)
        cols[0].metric("🌡️ Température", du.format_number(weather.get("temperature_c"), " °C"))
        cols[1].metric("💧 Humidité", du.format_number(weather.get("humidity_pct"), " %", 0))
        cols[2].metric("🌧️ Précipitations", du.format_number(weather.get("precipitation_mm"), " mm"))
        cols[3].metric("💨 Vent", du.format_number(weather.get("wind_speed_kmh"), " km/h"))


def render_kpis(kpis: dict[str, Any]) -> None:
    row1, row2 = st.columns(4), st.columns(4)
    row1[0].metric("Véhicules", f"{kpis['total']:,}".replace(",", " "))
    row1[1].metric("Disponibles", kpis["available"], help="Règle simplifiée : ni désactivé ni réservé")
    row1[2].metric("Batterie moyenne", du.format_number(kpis["avg_battery_pct"], " %"))
    row1[3].metric("Critiques (< 20 %)", kpis["critical"])
    row2[0].metric("Désactivés", kpis["disabled"])
    row2[1].metric("Réservés", kpis["reserved"])
    row2[2].metric("Autonomie moyenne", du.format_number(kpis["avg_range_km"], " km"))
    row2[3].metric("Snapshot", du.format_local(kpis.get("snapshot_ts")))


def render_map(vehicles: Any) -> None:
    st.subheader("Carte des véhicules")
    if vehicles.empty:
        st.info("Aucun véhicule ne correspond aux filtres.")
        return
    shown = vehicles.head(MAX_MARKERS)
    if len(vehicles) > MAX_MARKERS:
        st.caption(f"{MAX_MARKERS} véhicules affichés sur {len(vehicles)} (les plus faibles en batterie d'abord).")
    fmap = folium.Map(location=PARIS_CENTER, zoom_start=12, tiles="OpenStreetMap", prefer_canvas=True)
    for vehicle in shown.to_dict(orient="records"):
        folium.CircleMarker(
            location=(vehicle["lat"], vehicle["lon"]),
            radius=5,
            color=vehicle["color"],
            fill=True,
            fill_color=vehicle["color"],
            fill_opacity=0.85,
            weight=1,
            popup=folium.Popup(du.popup_html(vehicle), max_width=260),
            tooltip=f"{vehicle['bike_id']} — {du.format_number(vehicle['battery_pct'], ' %')}",
        ).add_to(fmap)
    legend = " ".join(
        f"<span style='color:{rules.LEVEL_COLORS[level]}'>●</span> {rules.LEVEL_LABELS[level]}"
        for level in (rules.LEVEL_CRITICAL, rules.LEVEL_LOW, rules.LEVEL_OK)
    )
    st.markdown(legend, unsafe_allow_html=True)
    st_folium(fmap, height=520, use_container_width=True, returned_objects=[], key="vehicle_map")


def render_charts(data: dict[str, Any]) -> None:
    st.subheader("Analyse de la flotte")
    c1, c2 = st.columns(2)
    battery = du.buckets_frame(data["battery"])
    c1.plotly_chart(px.bar(battery, x="intervalle", y="véhicules", title="Répartition des niveaux de batterie"),
                    use_container_width=True)
    autonomy = du.buckets_frame(data["range"])
    c2.plotly_chart(px.bar(autonomy, x="intervalle", y="véhicules", title="Distribution des autonomies"),
                    use_container_width=True)

    history = du.history_frame(data["history"])
    c3, c4 = st.columns(2)
    if history.empty:
        c3.info("Historique insuffisant pour tracer les évolutions.")
    else:
        c3.plotly_chart(px.line(history, x="snapshot_ts", y="avg_battery_pct", markers=True,
                                title="Évolution de la batterie moyenne (%)"), use_container_width=True)
        c4.plotly_chart(px.line(history, x="snapshot_ts", y="critical", markers=True,
                                title="Évolution du nombre de véhicules critiques",
                                color_discrete_sequence=[rules.LEVEL_COLORS[rules.LEVEL_CRITICAL]]),
                        use_container_width=True)

    c5, c6, c7 = st.columns(3)
    statuses = du.counts_frame(data["status"], du.STATUS_LABELS)
    c5.plotly_chart(px.pie(statuses, names="catégorie", values="véhicules", title="Répartition des statuts",
                           hole=0.4), use_container_width=True)
    levels = du.counts_frame(data["levels"], rules.LEVEL_LABELS)
    colors = {rules.LEVEL_LABELS[k]: v for k, v in rules.LEVEL_COLORS.items()}
    c6.plotly_chart(px.bar(levels, x="catégorie", y="véhicules", color="catégorie", color_discrete_map=colors,
                           title="Véhicules par niveau de batterie"), use_container_width=True)
    types = du.counts_frame(data["types"])
    c7.plotly_chart(px.bar(types, x="catégorie", y="véhicules", title="Véhicules par type"),
                    use_container_width=True)


def render_critical_table(vehicles: Any) -> None:
    critical = vehicles[vehicles["battery_level"] == rules.LEVEL_CRITICAL] if not vehicles.empty else vehicles
    with st.expander(f"🔴 Véhicules critiques dans la sélection ({len(critical)})", expanded=False):
        if critical.empty:
            st.write("Aucun véhicule critique.")
        else:
            st.dataframe(
                critical[["bike_id", "vehicle_type", "battery_pct", "range_km", "status_label", "lat", "lon"]],
                use_container_width=True,
                hide_index=True,
            )


def dashboard(filters: dict[str, Any], period: str) -> None:
    start, end = du.period_bounds(period)
    try:
        data = load_data(tuple(sorted(filters.items())), start, end)
    except ApiError as exc:
        st.error(f"Impossible de charger les données : {exc}")
        return
    vehicles = du.vehicles_frame(data["vehicles"]["items"])
    render_header(data)
    st.divider()
    render_kpis(data["kpis"])
    st.divider()
    render_map(vehicles)
    render_critical_table(vehicles)
    render_charts(data)


def main() -> None:
    filters, period, auto, interval = sidebar()
    if auto:
        st.fragment(run_every=interval)(dashboard)(filters, period)
    else:
        dashboard(filters, period)


main()
