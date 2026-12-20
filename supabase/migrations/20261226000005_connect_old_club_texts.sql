-- =============================================================================
-- FR-199, decision D5 = B: the old club texts get a club of the club table.
--
-- Before FR-199 a fencer typed the club as free text (tbl_registration.txt_club).
-- The user signed the connection list on 2026-12-20:
-- doc/plans/club-old-texts-connection-list-2026-12-20.html (rev 2).
-- The list has 137 texts with a club. A text that is not in the list gets no club.
--
-- The function finds an entry by its club text, with case and accents ignored
-- (fn_fold_name), because the entry IDs are different on LOCAL, CERT and PROD.
-- It changes no club text, and an entry that has a club keeps it.
-- The release that removes txt_club removes this function too (test CLUB.35).
-- Test: supabase/tests/169_club_old_texts.sql (CLUB.19).
-- =============================================================================

CREATE FUNCTION fn_connect_old_club_texts()
RETURNS INT
LANGUAGE sql
SET search_path = public
AS $$
  WITH old_text (txt_old, id_club) AS (
    VALUES
      ('A.O.L fencing club', 286),
      ('A.S. COMINI 1885', 2317),
      ('Akademia Szermierki Warszawa', 2726),
      ('AKS Mikołów', 2727),
      ('Associazione Scherma Pro Vercelli', 2373),
      ('Augusta Taurinorum', 2346),
      ('AZS AKF Kraków', 2750),
      ('AZS AWF Katowice', 2728),
      ('AZS AWF KATOWICE', 2728),
      ('Azs AWF Kraków', 2750),
      ('AZS AWF Warszawa', 2730),
      ('AZS AWF WARSZAWA', 2730),
      ('azs awf wwa', 2730),
      ('AZS AWFiS Gdańsk', 2755),
      ('AZS Poznań', 2773),
      ('AŠ Bratislava', 3016),
      ('BHSE', 2203),
      ('BTS BYTOM', 2734),
      ('Budakalász', 2219),
      ('BVSC', 2205),
      ('Bygdøy', 2700),
      ('Bytomskie Towarzystwo Szermiercze', 2734),
      ('Camden Fencing Club', 1370),
      ('CLUB DE ESGRIMA SANT CUGAT', 506),
      ('Club Scherma Firenze', 2504),
      ('Club Scherma Legnano', 2512),
      ('club scherma napoli', 2515),
      ('Club Scherma Roma', 2522),
      ('Cracovia 1906', 2751),
      ('CRO MK Zagreb', 282),
      ('CSKA', 156),
      ('d''Artagnan Ursynów', 2735),
      ('Danubius RSC', 2209),
      ('Dragon Lodz', 2736),
      ('Edinburgh Fencing Club', 1416),
      ('EFG Essen', 1748),
      ('Egyptian Fencing Club', 379),
      ('Essener Fechtsportgemeinschaft e.V.', 1748),
      ('Fechtklub Wiener Neudorf', 21),
      ('Fencing Legionowo', 2814),
      ('FF.OO', 2540),
      ('Fiamme oro Roma', 2540),
      ('FIDES LIVORNO', 2446),
      ('florete', 2624),
      ('Florete', 2624),
      ('Floretė', 2624),
      ('Fundacja Fundakcja Szczecin', 2738),
      ('Fundakcja', 2738),
      ('FundAkcja', 2738),
      ('Fundakcja Szczecin', 2738),
      ('Hamburger-Fecht-Club', 1840),
      ('Haverstock', 1460),
      ('Hellerup Faegte Klub', 353),
      ('Hiperaktiv SE Hungary', 2226),
      ('Hiperaktív', 2226),
      ('Hiperaktív SE', 2226),
      ('IKS AWF Warszawa', 2744),
      ('il Discobolo A.S.D. Sciacca (Sicily- Italy)', 2551),
      ('KKS Krakow', 2745),
      ('KKS Krakowski Klub Szermierzy', 2745),
      ('KKS Kraków', 2745),
      ('KKSz', 2746),
      ('KKSZ', 2746),
      ('Klub Szermierczy "Wrocławianie"', 2835),
      ('Koniński Klub Szermerczy', 2746),
      ('Koniński Klub Szermierczy', 2746),
      ('Krakowski klub szarmierczy', 2745),
      ('KS AGH Kraków', 2749),
      ('KS AZS-AWFiS Gdańsk', 2755),
      ('KS Cracovia 1906', 2751),
      ('KS D''ARTAGNAN URSYNÓW', 2735),
      ('KS KARABELA Wawrszawa', 2752),
      ('KS SAMORIN', 3021),
      ('KS Warszawianka', 2761),
      ('KS Wrocławianie', 2835),
      ('KSz Warszawianka', 2761),
      ('KSZ Warszawianka', 2761),
      ('Lansdowne', 1640),
      ('Laszlo''s', 1492),
      ('Le Glaive', 586),
      ('Lviv Academy of Fencing', 3105),
      ('Miekka-Miehet', 604),
      ('MKS KUSY', 2768),
      ('MLADOST', 139),
      ('MTV stuttgart', 1875),
      ('MUKS Victor Warszawa', 2771),
      ('MUKS VICTOR WARSZAWA', 2771),
      ('Norfolk Fencing Club', 1528),
      ('Paul Davis Fencing Academy', 1540),
      ('Piast Gliwice', 2775),
      ('Piccolo Teatro Milano FCA', 2322),
      ('PKSerm', 2776),
      ('Polski Klub Szermierczy', 2776),
      ('Polski Klub Szermierczy Warszawa', 2776),
      ('Polski Kub Szermierczy', 2776),
      ('Pont à Mousson', 1122),
      ('PRO VERCELLI', 2373),
      ('PTG SOKÓŁ 1893 MIELEC', 2778),
      ('Salle Paul Phoenix', 1584),
      ('Schermschool De Jordaan Amsterdam, Netherlands', 2689),
      ('SPWS', 2785),
      ('SPWS Łódz', 2785),
      ('Stowarzyszenie Polskich Weteranów Szermierki', 2785),
      ('SV Esslingen / NOR Bygdø FK', 2700),
      ('SVECHNIKOV', 153),
      ('Szermierz Łomianki', 2757),
      ('SZERMIERZ ŁOMIANKI', 2757),
      ('Szombathelyi Vivóakadémia', 2268),
      ('Szurka-Piszka', 2269),
      ('Tallinna Mõõk', 590),
      ('Tenterden', 1632),
      ('Tg landshut', 1963),
      ('TG Landshut', 1963),
      ('TJ SLAVOJ ČESKÝ TĚŠÍN', 311),
      ('Toruńska Akademia Floretu T.A.F. Toruń', 2793),
      ('Trion SC', 2278),
      ('Turun miekkailijat', 612),
      ('Törekvés', 2280),
      ('TÖREKVÉS Budapest', 2280),
      ('UAM Poznań', 2763),
      ('UKS 35 Bielawy', 2798),
      ('UKS Sokolik MOSiR Krosno', 2821),
      ('Vasas', 2283),
      ('Veresegyház VVSK', 2284),
      ('Veresegyházi VVSK', 2284),
      ('VVSK', 2284),
      ('Warszawianka Warszawa', 2761),
      ('Warta Muszkieter Poznań', 2832),
      ('Warta Muszkieterowie Poznań', 2832),
      ('Warta Poznań', 2832),
      ('Warta-Muszkieterowie Poznań', 2832),
      ('WARTA-MUSZKIETEROWIE POZNAŃ', 2832),
      ('WKSZ KOLEJARZ WROCŁAW', 2833),
      ('Wrocławianie', 2835),
      ('XAZS AWF WARSZAWA', 2730),
      ('Zagłębiowski Klub Szermierczy Sosnowiec', 2836),
      ('ZKS Sosnowiec', 2836)
  ), folded AS (
    SELECT DISTINCT fn_fold_name(btrim(o.txt_old)) AS txt_key, o.id_club FROM old_text o
  ), changed AS (
    UPDATE tbl_registration r
       SET id_club = f.id_club
      FROM folded f
     WHERE r.id_club IS NULL
       AND r.txt_club IS NOT NULL
       AND fn_fold_name(btrim(r.txt_club)) = f.txt_key
    RETURNING r.id_registration
  )
  SELECT count(*)::INT FROM changed;
$$;

COMMENT ON FUNCTION fn_connect_old_club_texts() IS
  'FR-199 D5: gives each entry with an old club text of the signed list its club of tbl_fencing_club. Changes no text; an entry with a club keeps it.';

REVOKE ALL ON FUNCTION fn_connect_old_club_texts() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION fn_connect_old_club_texts() TO service_role;

SELECT fn_connect_old_club_texts();
