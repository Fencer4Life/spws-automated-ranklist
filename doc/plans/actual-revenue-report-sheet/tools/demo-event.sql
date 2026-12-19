-- LOCAL only: one invented event for the pictures of the actual revenue report
-- sheet (FR-197). Every name is invented. demo-event-drop.sql removes it all.
BEGIN;
DO $demo$
DECLARE
  v_ev INT;
BEGIN
  v_ev := fn_create_event('DEMO1-2026-2027', 'Turniej pokazowy Demowo', fn_active_season_id(),
                          (SELECT id_organizer FROM tbl_organizer WHERE txt_code = 'SPWS'), 'Demowo', '2026-12-13', '2026-12-13');
  UPDATE tbl_event SET txt_payee = 'DEMO PAYEE', txt_iban = 'PL 27 1140 2004 0000 3002 0135 5387',
                       bool_use_spws_registration = TRUE, num_entry_fee = 100, num_entry_fee_2w = 180,
                       num_entry_fee_3w = 240, txt_entry_fee_currency = 'PLN', enum_status = 'COMPLETED',
                       url_entry_list = 'register.html?event=DEMO1-2026-2027&view=list'
   WHERE id_event = v_ev;
  INSERT INTO tbl_registration (id_event, txt_surname, txt_first_name, enum_gender, int_birth_year, arr_weapons, txt_country)
  VALUES (v_ev, 'PRZYKŁADOWY', 'Jan',     'M', 1970, ARRAY['EPEE', 'SABRE']::enum_weapon_type[], 'POL'),
         (v_ev, 'WZOROWA',     'Anna',    'F', 1975, ARRAY['EPEE', 'FOIL', 'SABRE']::enum_weapon_type[], 'POL'),
         (v_ev, 'TESTOWY',     'Piotr',   'M', 1965, ARRAY['FOIL']::enum_weapon_type[], 'POL'),
         (v_ev, 'ŻÓŁWIK',      'Łucja',   'F', 1980, ARRAY['EPEE']::enum_weapon_type[], 'POL'),
         (v_ev, 'NIEOBECNY',   'Adam',    'M', 1972, ARRAY['SABRE']::enum_weapon_type[], 'POL'),
         (v_ev, 'MODELOWY',    'Karol',   'M', 1968, ARRAY['EPEE', 'FOIL']::enum_weapon_type[], 'POL');
  PERFORM fn_replace_event_participants(v_ev, jsonb_build_array(
    jsonb_build_object('weapon', 'EPEE',  'name', 'Przykladowy Jan',  'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', NULL,       'status', NULL,        'key', 'przykladowy jan|POL'),
    jsonb_build_object('weapon', 'SABRE', 'name', 'Przykladowy Jan',  'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', 'DNF',      'status', NULL,        'key', 'przykladowy jan|POL'),
    jsonb_build_object('weapon', 'EPEE',  'name', 'Wzorowa Anna',     'country', 'POL', 'gender', 'F', 'category', 'V2', 'mark', NULL,       'status', NULL,        'key', 'wzorowa anna|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Wzorowa Anna',     'country', 'POL', 'gender', 'F', 'category', 'V2', 'mark', NULL,       'status', NULL,        'key', 'wzorowa anna|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Testowy Piotr',    'country', 'POL', 'gender', 'M', 'category', 'V3', 'mark', 'DNQ',      'status', NULL,        'key', 'testowy piotr|POL'),
    jsonb_build_object('weapon', 'EPEE',  'name', 'Zolwik Lucja',     'country', 'POL', 'gender', 'F', 'category', 'V1', 'mark', NULL,       'status', 'Scratched', 'key', 'zolwik lucja|POL'),
    jsonb_build_object('weapon', 'SABRE', 'name', 'Nieobecny Adam',   'country', 'POL', 'gender', 'M', 'category', 'V2', 'mark', 'DNS',      'status', 'Scratched', 'key', 'nieobecny adam|POL'),
    jsonb_build_object('weapon', 'EPEE',  'name', 'Modelowy Karol',   'country', 'POL', 'gender', 'M', 'category', 'V3', 'mark', 'EXCLUDED', 'status', NULL,        'key', 'modelowy karol|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Modelowy Karol',   'country', 'POL', 'gender', 'M', 'category', 'V3', 'mark', NULL,       'status', NULL,        'key', 'modelowy karol|POL'),
    jsonb_build_object('weapon', 'FOIL',  'name', 'Gastfechter Hans', 'country', 'GER', 'gender', NULL, 'category', NULL, 'mark', NULL,      'status', NULL,        'key', 'gastfechter hans|GER'),
    jsonb_build_object('weapon', 'SABRE', 'name', 'Gastfechter Hans', 'country', 'GER', 'gender', NULL, 'category', NULL, 'mark', NULL,      'status', NULL,        'key', 'gastfechter hans|GER')));
  INSERT INTO tbl_event_report_token (uuid_token, id_event) VALUES ('11111111-2222-4333-8444-555555555555', v_ev);
END $demo$;
COMMIT;
