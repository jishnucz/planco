"""Demo project. ALL DATA IS FICTITIOUS SAMPLE DATA for demonstrating the tool."""
from __future__ import annotations

from app.geometry.generator import generate_layouts
from app.geometry.units import feet_inches_to_mm
from app.model.schema import (
    Assumption, BuildingModel, Plot, Point, ProjectInfo, Requirements, RoomRequest, RoomType, Setbacks,
)


def demo_inputs() -> BuildingModel:
    w, d = feet_inches_to_mm(40), feet_inches_to_mm(60)  # 40 ft x 60 ft rectangular plot
    m = BuildingModel(
        project=ProjectInfo(name="Sample Residence (fictitious)", client_name="Sample Client (fictitious)",
                            location="Sample village, Thrissur district, Kerala (fictitious)",
                            designer_name="", designer_registration="", display_units="ft-in", is_sample_data=True,
                            applicant_name="SAMPLE APPLICANT (FICTITIOUS)", applicant_address="Sample House\nSample Village\nThrissur - 000000",
                            proposal="PROPOSED RESIDENTIAL BUILDING"),
        plot=Plot(boundary=[Point(x=0, y=0), Point(x=w, y=0), Point(x=w, y=d), Point(x=0, y=d)],
                  stated_area_m2=round(w * d / 1e6, 2), road_side="S", road_width_m=6.0, north_angle_deg=0.0,
                  survey_number="000/0 (sample)", block_number="00", thandaper_number="0000", village="Sample",
                  taluk="Sample", district="Thrissur", local_body_type="panchayat", local_body_name="Sample",
                  neighbours={"N": "PROPERTY OF SAMPLE NEIGHBOUR", "E": "PROPERTY OF SAMPLE NEIGHBOUR", "W": "PROPERTY OF SAMPLE NEIGHBOUR"},
                  setbacks=Setbacks(front=3000, rear=1500, left=1200, right=1000, verified=False,
                                    source="Sample values for the demo; not verified against any rule.")),
        requirements=Requirements(bedrooms=3, attached_baths=2, common_baths=1, staircase=True, floors=1,
                                  target_builtup_m2=120, budget_inr=3_500_000, staircase_near_entrance=False,
                                  room_requests=[RoomRequest(type=RoomType.bedroom, name="Master Bedroom",
                                                             clear_width=feet_inches_to_mm(12), clear_depth=feet_inches_to_mm(12))]),
        assumptions=[Assumption(category="sample", text="This is fictitious sample data created to demonstrate the tool.")],
    )
    return m


def demo_model() -> BuildingModel:
    base = demo_inputs()
    res = generate_layouts(base, count=1, seed=7)
    return res.models[0] if res.models else base
