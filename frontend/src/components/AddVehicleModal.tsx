import React, { useState } from "react";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import type { VehicleCreatePayload } from "../types/compliance";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreate: (payload: VehicleCreatePayload) => Promise<void>;
}

export const AddVehicleModal: React.FC<Props> = ({
  open,
  onClose,
  onCreate,
}) => {
  const [vehicleNumber, setVehicleNumber] = useState("");
  const [vehicleType, setVehicleType] = useState("Heavy Truck");
  const [fuelType, setFuelType] = useState("Diesel");
  const [depotSite, setDepotSite] = useState("");
  const [showInsurance, setShowInsurance] = useState(false);
  const [policyNumber, setPolicyNumber] = useState("");
  const [provider, setProvider] = useState("");
  const [validUpto, setValidUpto] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!vehicleNumber.trim() || !depotSite.trim()) {
      setError("Please enter Vehicle Number and Depot / Site.");
      return;
    }

    setSaving(true);
    try {
      await onCreate({
        vehicle_number: vehicleNumber.trim().toUpperCase(),
        vehicle_type: vehicleType,
        fuel_type: fuelType,
        depot_site: depotSite.trim(),
        insurance_policy_number: policyNumber.trim() || null,
        insurance_provider: provider.trim() || null,
        insurance_valid_upto: validUpto || null,
      });
      setVehicleNumber("");
      setDepotSite("");
      setPolicyNumber("");
      setProvider("");
      setValidUpto("");
      setShowInsurance(false);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create vehicle.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-card modal-simple">
        <div className="modal-header">
          <div>
            <h3>Add New Vehicle</h3>
            <p className="doc-hint">
              Create a vehicle to start its statutory compliance checklist.
            </p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="form-grid-2">
            <label className="field">
              <span>
                Vehicle Number <em>*</em>
              </span>
              <input
                type="text"
                placeholder="e.g. MH-12-TR-9001"
                value={vehicleNumber}
                onChange={(e) => setVehicleNumber(e.target.value)}
              />
            </label>

            <label className="field">
              <span>
                Depot / Site <em>*</em>
              </span>
              <input
                type="text"
                placeholder="e.g. Pune Central Depot"
                value={depotSite}
                onChange={(e) => setDepotSite(e.target.value)}
              />
            </label>

            <label className="field">
              <span>
                Vehicle Type <em>*</em>
              </span>
              <select
                value={vehicleType}
                onChange={(e) => setVehicleType(e.target.value)}
              >
                <option value="Heavy Truck">Heavy Truck</option>
                <option value="Trailer">Trailer (Shows Trolley)</option>
                <option value="Passenger Bus">Passenger Bus</option>
                <option value="Utility Van">Utility Van</option>
                <option value="Tipper">Tipper</option>
              </select>
            </label>

            <label className="field">
              <span>
                Fuel Type <em>*</em>
              </span>
              <select
                value={fuelType}
                onChange={(e) => setFuelType(e.target.value)}
              >
                <option value="Diesel">Diesel (Shows PUC)</option>
                <option value="Petrol">Petrol</option>
                <option value="CNG">CNG</option>
                <option value="Electric">Electric</option>
              </select>
            </label>
          </div>

          <button
            type="button"
            className="collapse-toggle"
            onClick={() => setShowInsurance((v) => !v)}
          >
            <span>Existing Insurance Details (Optional)</span>
            {showInsurance ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          </button>

          {showInsurance && (
            <div className="form-grid-2" style={{ marginTop: 10 }}>
              <label className="field">
                <span>Policy Number</span>
                <input
                  type="text"
                  placeholder="Optional policy number"
                  value={policyNumber}
                  onChange={(e) => setPolicyNumber(e.target.value)}
                />
              </label>

              <label className="field">
                <span>Insurance Provider</span>
                <input
                  type="text"
                  placeholder="e.g. ICICI Lombard"
                  value={provider}
                  onChange={(e) => setProvider(e.target.value)}
                />
              </label>

              <label className="field">
                <span>Insurance Valid Upto</span>
                <input
                  type="date"
                  value={validUpto}
                  onChange={(e) => setValidUpto(e.target.value)}
                />
              </label>
            </div>
          )}

          {error && (
            <div className="inline-alert inline-alert-error">
              <span>{error}</span>
            </div>
          )}

          <div className="modal-actions">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Creating..." : "Create & Continue →"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
