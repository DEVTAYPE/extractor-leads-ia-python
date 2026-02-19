"""
Prueba real de Fase 1 — extraccion desde Google Maps via Apify.
Ejecutar: python run_fase1_test.py
"""
import json
import logging
from src.maps_extractor import extract_maps_leads

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

if __name__ == "__main__":
    print("\n=== Test Real Fase 1 — Google Maps via Apify ===\n")

    leads = extract_maps_leads("Dentistas", "Madrid", max_results=2)

    print(f"\nLeads obtenidos: {len(leads)}\n")

    for i, lead in enumerate(leads, 1):
        print(f"--- Lead {i} ---")
        for campo, valor in lead.items():
            if campo != "_hash" and valor is not None:
                print(f"  {campo}: {valor}")
        print()

    print("JSON completo del primer lead:")
    print(json.dumps(leads[0], ensure_ascii=False, indent=2))
