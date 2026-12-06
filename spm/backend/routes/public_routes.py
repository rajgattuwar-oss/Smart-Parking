from flask import Blueprint, request
from utils.response_utils import api_success, api_error
from services.facility_service import get_all_facilities, get_facility_details, filter_slots
from database.connection import fetch_all, execute_query

public_bp = Blueprint('public', __name__, url_prefix='/api/public')

@public_bp.route('/facilities', methods=['GET'])
def list_public_facilities():
    search = request.args.get('search')
    facilities = get_all_facilities(active_only=True, search=search)
    return api_success(facilities)

@public_bp.route('/facilities/<int:facility_id>', methods=['GET'])
def facility_detail(facility_id):
    details = get_facility_details(facility_id)
    if not details:
        return api_error("Parking facility not found.", status_code=404)
    return api_success(details)

@public_bp.route('/facilities/<int:facility_id>/slots', methods=['GET'])
def filter_facility_slots(facility_id):
    vehicle_type = request.args.get('vehicle_type')
    slot_type = request.args.get('slot_type')
    status = request.args.get('status')
    max_price = request.args.get('max_price')

    slots = filter_slots(facility_id, vehicle_type, slot_type, status, max_price)
    return api_success(slots)

@public_bp.route('/rates', methods=['GET'])
def public_rates():
    facility_id = request.args.get('facility_id')
    query = """
        SELECT rr.*, f.name AS facility_name
        FROM rate_rules rr
        LEFT JOIN parking_facilities f ON rr.facility_id = f.id
        WHERE rr.is_active = TRUE
    """
    params = []
    if facility_id:
        query += " AND (rr.facility_id = %s OR rr.facility_id IS NULL)"
        params.append(facility_id)
    query += " ORDER BY rr.vehicle_type, rr.slot_type"

    rules = fetch_all(query, tuple(params))
    return api_success(rules)

@public_bp.route('/feedback', methods=['GET'])
def public_feedback():
    query = """
        SELECT 
            fb.rating, fb.comments, fb.created_at,
            u.full_name AS customer_name,
            f.name AS facility_name, f.city AS facility_city
        FROM feedback fb
        JOIN users u ON fb.customer_id = u.id
        JOIN parking_sessions ps ON fb.session_id = ps.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        WHERE fb.is_approved = TRUE
        ORDER BY fb.created_at DESC
        LIMIT 10
    """
    reviews = fetch_all(query)
    return api_success(reviews)

@public_bp.route('/contact', methods=['POST'])
def public_contact():
    data = request.get_json() or {}
    name = data.get('name', '').strip()
    email = data.get('email', '').strip()
    subject = data.get('subject', '').strip()
    message = data.get('message', '').strip()

    if not name or not email or not message:
        return api_error("Name, email, and message are required.")

    # In a full deployment, this can send an email or store in an inquiries table
    return api_success(message="Thank you! We have received your inquiry and our support team will respond shortly.")
