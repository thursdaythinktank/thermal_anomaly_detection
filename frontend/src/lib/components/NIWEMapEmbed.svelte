<script lang="ts">
	export let lat: number;
	export let lng: number;

	// NIWE doesn't support iframe embedding (CSP blocks it) or deep-linking to coordinates
	// So we just provide a link with the coordinates for manual lookup
	const niweBaseUrl = 'https://maps.niwe.res.in/resource_map/map/solar/';
</script>

<div class="niwe-link-container">
	<div class="niwe-header">
		<svg class="niwe-icon" fill="none" stroke="currentColor" viewBox="0 0 24 24">
			<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 20l-5.447-2.724A1 1 0 013 16.382V5.618a1 1 0 011.447-.894L9 7m0 13l6-3m-6 3V7m6 10l4.553 2.276A1 1 0 0021 18.382V7.618a1 1 0 00-.553-.894L15 4m0 13V4m0 0L9 7"/>
		</svg>
		<div class="niwe-info">
			<h4 class="niwe-title">NIWE Solar Resource Map</h4>
			<p class="niwe-description">
				View detailed solar irradiance data from India's National Institute of Wind Energy
			</p>
		</div>
	</div>

	<div class="coordinates-box">
		<span class="coord-label">Site coordinates:</span>
		<span class="coord-value">{lat.toFixed(6)}°N, {lng.toFixed(6)}°E</span>
	</div>

	<a
		href={niweBaseUrl}
		target="_blank"
		rel="noopener noreferrer"
		class="open-niwe-btn"
	>
		<svg class="btn-icon" fill="none" stroke="currentColor" viewBox="0 0 24 24">
			<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"/>
		</svg>
		Open NIWE Resource Portal
	</a>

	<p class="niwe-hint">
		Navigate to the coordinates above on the NIWE map to view local solar resource data
	</p>
</div>

<style>
	.niwe-link-container {
		padding: 1.25rem;
		background: linear-gradient(135deg, #ecfdf5 0%, #d1fae5 100%);
		border: 1px solid #a7f3d0;
		border-radius: 0.75rem;
		display: flex;
		flex-direction: column;
		gap: 1rem;
	}

	.niwe-header {
		display: flex;
		gap: 0.75rem;
		align-items: flex-start;
	}

	.niwe-icon {
		width: 2rem;
		height: 2rem;
		color: #059669;
		flex-shrink: 0;
	}

	.niwe-info {
		flex: 1;
	}

	.niwe-title {
		margin: 0;
		font-size: 0.95rem;
		font-weight: 600;
		color: #065f46;
	}

	.niwe-description {
		margin: 0.25rem 0 0 0;
		font-size: 0.8rem;
		color: #047857;
	}

	.coordinates-box {
		background: white;
		padding: 0.625rem 0.875rem;
		border-radius: 0.5rem;
		display: flex;
		justify-content: space-between;
		align-items: center;
		font-size: 0.85rem;
	}

	.coord-label {
		color: #6b7280;
	}

	.coord-value {
		font-family: ui-monospace, monospace;
		font-weight: 600;
		color: #1f2937;
	}

	.open-niwe-btn {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 0.5rem;
		padding: 0.625rem 1rem;
		background: #059669;
		color: white;
		font-weight: 600;
		font-size: 0.875rem;
		border-radius: 0.5rem;
		text-decoration: none;
		transition: background-color 0.2s;
	}

	.open-niwe-btn:hover {
		background: #047857;
	}

	.btn-icon {
		width: 1.125rem;
		height: 1.125rem;
	}

	.niwe-hint {
		margin: 0;
		font-size: 0.75rem;
		color: #6b7280;
		text-align: center;
	}
</style>
