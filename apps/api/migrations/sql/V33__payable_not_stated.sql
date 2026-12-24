-- Doplata za koju izvor ne kaze da li se placa agenciji ili na licu mesta. Do sada je adapter morao
-- da pogadja. Postojeci redovi se ne menjaju.
ALTER TABLE surcharge
    DROP CONSTRAINT surcharge_payable_check,
    ADD CONSTRAINT surcharge_payable_check
        CHECK (payable IN ('IN_ADVANCE', 'ON_SITE', 'NOT_STATED'));
