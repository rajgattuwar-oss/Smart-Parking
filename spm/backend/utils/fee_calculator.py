import math
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from database.connection import fetch_one, fetch_all

# Default fallback vehicle tariffs (used if no specific database rule matches)
DEFAULT_VEHICLE_RATES = {
    'two_wheeler': {'hourly': Decimal('20.00'), 'daily_max': Decimal('200.00'), 'grace': 15, 'min_charge': Decimal('5.00')},
    'four_wheeler': {'hourly': Decimal('40.00'), 'daily_max': Decimal('400.00'), 'grace': 15, 'min_charge': Decimal('10.00')},
    'ev': {'hourly': Decimal('50.00'), 'daily_max': Decimal('500.00'), 'grace': 15, 'min_charge': Decimal('10.00')},
    'heavy_vehicle': {'hourly': Decimal('80.00'), 'daily_max': Decimal('800.00'), 'grace': 15, 'min_charge': Decimal('20.00')}
}

class ParkingFeeResult(tuple):
    """
    Dual representation result: works as a 5-tuple:
    (total_amount, parking_fee, penalty_fee, duration_minutes, billed_rate_snapshot)
    AND as a dictionary / object with property access.
    """
    def __new__(cls, total_amount, parking_fee, penalty_fee, duration_minutes, snapshot):
        return super().__new__(cls, (total_amount, parking_fee, penalty_fee, duration_minutes, snapshot))

    @property
    def total_fee(self):
        return self[0]

    @property
    def total_amount(self):
        return self[0]

    @property
    def base_fee(self):
        return self[1]

    @property
    def parking_fee(self):
        return self[1]

    @property
    def penalty_fee(self):
        return self[2]

    @property
    def duration_minutes(self):
        return self[3]

    @property
    def rate_snapshot(self):
        return self[4]

    def __getitem__(self, key):
        if isinstance(key, str):
            if key in ('total_fee', 'total_amount'):
                return self[0]
            elif key in ('base_fee', 'parking_fee'):
                return self[1]
            elif key == 'penalty_fee':
                return self[2]
            elif key == 'duration_minutes':
                return self[3]
            elif key in ('rate_snapshot', 'snapshot'):
                return self[4]
            elif key == 'chargeable_intervals':
                return self[4].get('billable_minutes', self[3])
            elif key == 'is_grace_period':
                return self[4].get('is_grace_period', False)
            elif key == 'rate_rule_name':
                return self[4].get('rule_name') or 'Standard Tariff'
            elif key in self[4]:
                return self[4][key]
        return super().__getitem__(key)

def get_system_tax_percentage():
    """Look up configured tax/GST percentage from system_settings, defaults to 0.00"""
    try:
        setting = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = 'tax_percentage'")
        if setting and setting['setting_value']:
            return Decimal(str(setting['setting_value']))
    except Exception:
        pass
    return Decimal('0.00')

def get_system_setting(key, default_value=None):
    """Fetch setting from system_settings with safe default fallback."""
    try:
        row = fetch_one("SELECT setting_value FROM system_settings WHERE setting_key = %s", (key,))
        if row and row['setting_value'] is not None:
            return row['setting_value']
    except Exception:
        pass
    return default_value

def get_applicable_rate_rule(facility_id=None, vehicle_type='four_wheeler', slot_type='standard', as_of_time=None, allow_fallback=True):
    """
    Find best matching rate rule with strict respect to:
    - effective_from <= as_of_time
    - effective_to IS NULL OR effective_to >= as_of_time
    - is_active = TRUE
    - facility_id, vehicle_type, slot_type
    
    Order of precedence:
    1. Facility + Vehicle Type + Slot Type (Exact match)
    2. Facility + Vehicle Type + 'standard' slot (if slot_type != standard)
    3. Global (facility_id IS NULL) + Vehicle Type + Slot Type (Exact match)
    4. Global + Vehicle Type + 'standard' slot
    5. Vehicle-specific system default fallback (if allow_fallback is True).
    """
    # Allow passing vehicle_type as first positional argument if string vehicle type
    if isinstance(facility_id, str) and facility_id in ('two_wheeler', 'four_wheeler', 'ev', 'heavy_vehicle'):
        vehicle_type = facility_id
        facility_id = None

    if as_of_time is None:
        as_of_time = datetime.now()
    elif isinstance(as_of_time, str):
        as_of_time = datetime.fromisoformat(as_of_time.replace('Z', ''))

    def _normalize_rule(r):
        if not r:
            return None
        r['is_fallback'] = False
        r['hourly_rate'] = Decimal(str(r.get('hourly_rate') or '40.00'))
        r['rate_per_interval'] = r['hourly_rate']
        r['grace_period_mins'] = int(r.get('grace_period_mins') or 15)
        r['grace_period_minutes'] = r['grace_period_mins']
        r['daily_max_rate'] = Decimal(str(r['daily_max_rate'])) if r.get('daily_max_rate') else None
        r['min_parking_charge'] = Decimal(str(r['min_parking_charge'])) if r.get('min_parking_charge') else None
        return r

    # 1. Facility specific exact match
    if facility_id:
        query = """
            SELECT * FROM rate_rules 
            WHERE facility_id = %s 
              AND vehicle_type = %s 
              AND slot_type = %s 
              AND is_active = TRUE
              AND effective_from <= %s
              AND (effective_to IS NULL OR effective_to >= %s)
            ORDER BY id DESC LIMIT 1
        """
        rule = fetch_one(query, (facility_id, vehicle_type, slot_type, as_of_time, as_of_time))
        if rule:
            return _normalize_rule(rule)

    # 2. Facility with vehicle type and standard slot fallback
    if facility_id and slot_type != 'standard':
        query = """
            SELECT * FROM rate_rules 
            WHERE facility_id = %s 
              AND vehicle_type = %s 
              AND slot_type = 'standard'
              AND is_active = TRUE
              AND effective_from <= %s
              AND (effective_to IS NULL OR effective_to >= %s)
            ORDER BY id DESC LIMIT 1
        """
        rule = fetch_one(query, (facility_id, vehicle_type, as_of_time, as_of_time))
        if rule:
            return _normalize_rule(rule)

    # 3. Global rule exact match (facility_id IS NULL)
    query = """
        SELECT * FROM rate_rules 
        WHERE facility_id IS NULL 
          AND vehicle_type = %s 
          AND slot_type = %s 
          AND is_active = TRUE
          AND effective_from <= %s
          AND (effective_to IS NULL OR effective_to >= %s)
        ORDER BY id DESC LIMIT 1
    """
    rule = fetch_one(query, (vehicle_type, slot_type, as_of_time, as_of_time))
    if rule:
        return _normalize_rule(rule)

    # 4. Global generic vehicle rule with standard slot fallback
    if slot_type != 'standard':
        query = """
            SELECT * FROM rate_rules 
            WHERE facility_id IS NULL 
              AND vehicle_type = %s 
              AND slot_type = 'standard'
              AND is_active = TRUE
              AND effective_from <= %s
              AND (effective_to IS NULL OR effective_to >= %s)
            ORDER BY id DESC LIMIT 1
        """
        rule = fetch_one(query, (vehicle_type, as_of_time, as_of_time))
        if rule:
            return _normalize_rule(rule)

    # If fallback is disallowed, return None so callers can raise a clear configuration error
    if not allow_fallback:
        return None

    # 5. Vehicle-specific system default fallback
    def_conf = DEFAULT_VEHICLE_RATES.get(vehicle_type, DEFAULT_VEHICLE_RATES['four_wheeler'])
    return {
        'id': None,
        'rule_name': f'Default {vehicle_type.replace("_", " ").title()} Tariff',
        'facility_id': facility_id,
        'vehicle_type': vehicle_type,
        'slot_type': slot_type,
        'hourly_rate': def_conf['hourly'],
        'rate_per_interval': def_conf['hourly'],
        'grace_period_mins': def_conf['grace'],
        'grace_period_minutes': def_conf['grace'],
        'daily_max_rate': def_conf['daily_max'],
        'min_parking_charge': def_conf.get('min_charge'),
        'is_active': True,
        'is_fallback': True,
        'rule_source': 'system_default_fallback'
    }

def calculate_parking_fee(entry_time, exit_time, vehicle_type='four_wheeler', slot_type='standard', facility_id=None, 
                          base_slot_rate=None, reservation_end_time=None, billing_mode='per_minute',
                          apply_grace_period=False, min_parking_charge=None, daily_max_rate=None,
                          rounding_policy='per_started_minute'):
    """
    Authoritative Server-Side Parking Fee Calculation Engine.
    
    FORMULA:
        Per-minute rate = Hourly rate / 60
        Billable minutes = actual elapsed parking time according to rounding policy (charging per started minute by default).
        Base parking fee = Billable minutes × Per-minute rate
        
    CONFIGURABLE RULES:
    - Per-minute billing (default)
    - Optional grace period (waives base fee if exit within grace window and apply_grace_period=True)
    - Optional minimum parking charge
    - Optional daily maximum cap (per 24-hour cycle)
    - Optional overstay penalty (against reservation end time)
    - Configured taxes (e.g. GST)
    
    RETURNS:
        ParkingFeeResult(total_amount, parking_fee, penalty_fee, duration_minutes, billed_rate_snapshot)
    """
    if entry_time is None or exit_time is None:
        raise ValueError("Entry time and exit time are required for parking fee calculation.")

    if isinstance(entry_time, str):
        entry_time_clean = entry_time.replace('Z', '').replace(' ', 'T')
        entry_time = datetime.fromisoformat(entry_time_clean)
    if isinstance(exit_time, str):
        exit_time_clean = exit_time.replace('Z', '').replace(' ', 'T')
        exit_time = datetime.fromisoformat(exit_time_clean)

    if exit_time < entry_time:
        exit_time = entry_time

    duration_delta = exit_time - entry_time
    total_seconds = max(0, int(duration_delta.total_seconds()))

    # Duration in elapsed minutes (for reporting/display)
    duration_minutes = int(total_seconds / 60)

    # Determine billable minutes based on rounding policy:
    # "charging per started minute as the default"
    if rounding_policy == 'per_started_minute':
        billable_minutes = math.ceil(total_seconds / 60) if total_seconds > 0 else 0
    elif rounding_policy == 'exact_minute':
        billable_minutes = round(total_seconds / 60)
    else:
        billable_minutes = math.ceil(total_seconds / 60) if total_seconds > 0 else 0

    # Retrieve MySQL tariff rule as of entry time
    rule = get_applicable_rate_rule(facility_id, vehicle_type, slot_type, as_of_time=entry_time, allow_fallback=True)
    if not rule or (not rule.get('hourly_rate') and not base_slot_rate):
        raise ValueError(f"No active parking tariff configured for facility ID {facility_id} and vehicle type '{vehicle_type}'. Please configure rate rules in Admin.")

    hourly_rate = Decimal(str(base_slot_rate or rule.get('hourly_rate') or '40.00'))
    grace_period_mins = int(rule.get('grace_period_mins') or 15)
    
    # Daily maximum tariff cap
    rule_daily_max = Decimal(str(rule['daily_max_rate'])) if rule.get('daily_max_rate') else None
    effective_daily_max = Decimal(str(daily_max_rate)) if daily_max_rate is not None else rule_daily_max

    # Minimum parking charge
    rule_min_charge = Decimal(str(rule['min_parking_charge'])) if rule.get('min_parking_charge') else None
    effective_min_charge = Decimal(str(min_parking_charge)) if min_parking_charge is not None else rule_min_charge

    # Check global system setting for grace period if not explicitly overridden
    if not apply_grace_period:
        sys_grace_setting = get_system_setting('enable_grace_period', 'false')
        if str(sys_grace_setting).lower() in ('true', '1', 'yes'):
            apply_grace_period = True

    # Per-minute rate: Hourly rate / 60
    # High-precision Decimal calculation
    per_minute_rate = hourly_rate / Decimal('60.00')

    # -------------------------------------------------------------------------
    # STEP 1: Base Parking Fee Calculation
    # -------------------------------------------------------------------------
    is_grace_period = False

    if apply_grace_period and billable_minutes <= grace_period_mins:
        parking_fee = Decimal('0.00')
        is_grace_period = True
    else:
        if billing_mode == 'hourly':
            # Hourly interval mode for backward compatibility if explicitly requested
            billable_hours = math.ceil(billable_minutes / 60) if billable_minutes > 0 else 0
            raw_fee = hourly_rate * Decimal(str(billable_hours))
        else:
            # Standard Per-Minute Billing Mode (DEFAULT)
            # Base fee = Billable minutes × Per-minute rate
            raw_fee = round(Decimal(str(billable_minutes)) * per_minute_rate, 2)

        # Apply minimum parking charge if configured and not in grace period
        if effective_min_charge and raw_fee < effective_min_charge and billable_minutes > 0:
            raw_fee = effective_min_charge

        # Apply 24-hour Daily Maximum Tariff Cap
        if effective_daily_max and raw_fee > effective_daily_max:
            full_days = billable_minutes // 1440
            rem_mins = billable_minutes % 1440
            rem_fee = round(Decimal(str(rem_mins)) * per_minute_rate, 2)
            capped_rem = min(rem_fee, effective_daily_max)
            parking_fee = (Decimal(str(full_days)) * effective_daily_max) + capped_rem
        else:
            parking_fee = raw_fee

    # -------------------------------------------------------------------------
    # STEP 2: Overstay Penalty Calculation
    # -------------------------------------------------------------------------
    penalty_fee = Decimal('0.00')
    penalty_reason = None
    if reservation_end_time:
        if isinstance(reservation_end_time, str):
            res_end_clean = reservation_end_time.replace('Z', '').replace(' ', 'T')
            reservation_end_time = datetime.fromisoformat(res_end_clean)

        if exit_time > reservation_end_time:
            overstay_seconds = max(0, int((exit_time - reservation_end_time).total_seconds()))
            overstay_mins = math.ceil(overstay_seconds / 60)
            
            # Allow 15-minute grace on reservation checkout before penalty applies
            if overstay_mins > 15:
                # Penalty: 1.5x regular per-minute rate, minimum INR 1.00 per minute
                penalty_per_min = max(per_minute_rate * Decimal('1.5'), Decimal('1.00'))
                penalty_fee = round(Decimal(str(overstay_mins)) * penalty_per_min, 2)
                penalty_reason = f"Overstayed reservation by {overstay_mins} minutes"

    # -------------------------------------------------------------------------
    # STEP 3: Tax Calculation (GST / Configured Tax)
    # -------------------------------------------------------------------------
    tax_pct = get_system_tax_percentage()
    subtotal = parking_fee + penalty_fee
    tax_amount = round(subtotal * (tax_pct / Decimal('100.00')), 2) if tax_pct > Decimal('0.00') else Decimal('0.00')
    total_amount = subtotal + tax_amount

    # Build comprehensive, immutable rate audit snapshot
    rate_snapshot = {
        "rule_id": rule.get('id'),
        "rule_name": rule.get('rule_name') or 'Standard Tariff',
        "facility_id": facility_id,
        "vehicle_type": vehicle_type,
        "slot_type": slot_type,
        "billing_mode": billing_mode,
        "rounding_policy": rounding_policy,
        "hourly_rate": float(hourly_rate),
        "per_minute_rate": float(round(per_minute_rate, 4)),
        "duration_minutes": duration_minutes,
        "duration_seconds": total_seconds,
        "billable_minutes": billable_minutes,
        "billable_hours": round(billable_minutes / 60, 2),
        "grace_period_mins": grace_period_mins,
        "is_grace_period": is_grace_period,
        "min_parking_charge": float(effective_min_charge) if effective_min_charge else None,
        "daily_max_rate": float(effective_daily_max) if effective_daily_max else None,
        "parking_fee": float(parking_fee),
        "base_parking_fee": float(parking_fee),
        "penalty_fee": float(penalty_fee),
        "penalty_reason": penalty_reason,
        "tax_percentage": float(tax_pct),
        "tax_amount": float(tax_amount),
        "total_amount": float(total_amount),
        "is_fallback_rule": bool(rule.get('is_fallback')),
        "calculated_at": datetime.now().isoformat()
    }

    return ParkingFeeResult(total_amount, parking_fee, penalty_fee, duration_minutes, rate_snapshot)

def calculate_realtime_session_estimate(entry_time, vehicle_type, slot_type, facility_id=None, 
                                        base_slot_rate=None, reservation_end_time=None,
                                        apply_grace_period=False):
    """
    Compute live parking amount from actual database entry timestamp up to current server time.
    Uses the exact same Per-Minute Billing Engine as staff exit checkout.
    """
    now = datetime.now()
    result = calculate_parking_fee(
        entry_time=entry_time,
        exit_time=now,
        vehicle_type=vehicle_type,
        slot_type=slot_type,
        facility_id=facility_id,
        base_slot_rate=base_slot_rate,
        reservation_end_time=reservation_end_time,
        apply_grace_period=apply_grace_period
    )
    total_amount, parking_fee, penalty_fee, duration_mins, snapshot = result

    entry_iso = entry_time.isoformat() if isinstance(entry_time, datetime) else str(entry_time)

    return {
        "current_server_time": now.isoformat(),
        "entry_time": entry_iso,
        "entry_time_iso": entry_iso,
        "duration_minutes": duration_mins,
        "billable_minutes": snapshot["billable_minutes"],
        "elapsed_hours": math.ceil(duration_mins / 60),
        "hourly_rate": snapshot["hourly_rate"],
        "per_minute_rate": snapshot["per_minute_rate"],
        "billing_mode": snapshot["billing_mode"],
        "estimated_parking_fee": float(parking_fee),
        "estimated_penalty_fee": float(penalty_fee),
        "estimated_tax_amount": snapshot["tax_amount"],
        "estimated_total_amount": float(total_amount),
        "total_estimated_fee": float(total_amount),
        "base_fee": float(parking_fee),
        "overstay_penalty": float(penalty_fee),
        "tax_amount": snapshot["tax_amount"],
        "applied_rate_per_interval": snapshot["hourly_rate"],
        "is_grace_period": snapshot["is_grace_period"],
        "rate_rule_name": snapshot.get("rule_name") or "Standard Tariff",
        "snapshot": snapshot,
        "disclaimer": "Estimated parking amount. Final amount is calculated when the vehicle exits."
    }
