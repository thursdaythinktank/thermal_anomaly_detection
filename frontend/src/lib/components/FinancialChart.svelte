<script lang="ts">
	import { onMount } from 'svelte';
	import { api, type FinancialProjection } from '$api/client';

	export let siteId: string;

	let loading = true;
	let error: string | null = null;
	let projection: FinancialProjection | null = null;
	let electricityRate = 0.08; // Default INR/kWh

	onMount(() => {
		loadProjection();
	});

	async function loadProjection() {
		loading = true;
		error = null;

		try {
			projection = await api.getFinancialProjection(siteId, electricityRate);
		} catch (e) {
			error = e instanceof Error ? e.message : 'Failed to load financial projection';
		} finally {
			loading = false;
		}
	}

	function formatCurrency(amount: number): string {
		return new Intl.NumberFormat('en-IN', {
			style: 'currency',
			currency: 'INR',
			maximumFractionDigits: 0
		}).format(amount);
	}

	function formatNumber(n: number, decimals = 0): string {
		return n.toLocaleString('en-IN', { maximumFractionDigits: decimals });
	}

	function getPerformanceColor(ratio: number): string {
		if (ratio >= 0.9) return 'text-green-600';
		if (ratio >= 0.75) return 'text-yellow-600';
		return 'text-red-600';
	}

	$: if (electricityRate) {
		loadProjection();
	}
</script>

{#if loading}
	<div class="flex justify-center py-8">
		<div class="animate-spin rounded-full h-8 w-8 border-b-2 border-solar-500"></div>
	</div>
{:else if error}
	<div class="bg-yellow-50 border border-yellow-200 rounded-lg p-4">
		<p class="text-sm text-yellow-800">{error}</p>
		<button class="mt-2 text-sm text-yellow-600 hover:text-yellow-800" on:click={() => loadProjection()}>
			Retry
		</button>
	</div>
{:else if projection}
	<div class="space-y-6">
		<!-- Electricity rate input -->
		<div>
			<label class="block text-sm font-medium text-gray-700 mb-1">
				Electricity Rate (₹/kWh)
			</label>
			<input
				type="number"
				bind:value={electricityRate}
				min="0.01"
				max="20"
				step="0.01"
				class="w-full px-3 py-2 border border-gray-300 rounded-md text-sm focus:ring-solar-500 focus:border-solar-500"
			/>
		</div>

		<!-- Performance ratio -->
		<div class="bg-gray-50 rounded-lg p-4">
			<div class="text-xs text-gray-500 uppercase tracking-wide mb-1">Performance Ratio</div>
			<div class="text-3xl font-bold {getPerformanceColor(projection.performance_ratio)}">
				{(projection.performance_ratio * 100).toFixed(1)}%
			</div>
			<div class="text-xs text-gray-500 mt-1">
				Actual vs Google Solar potential
			</div>
		</div>

		<!-- Energy comparison -->
		<div class="grid grid-cols-2 gap-4">
			<div class="bg-blue-50 rounded-lg p-4">
				<div class="text-xs text-blue-600 uppercase tracking-wide">Google Estimate</div>
				<div class="text-lg font-bold text-blue-900">
					{formatNumber(projection.google_yearly_kwh)} kWh/yr
				</div>
			</div>
			<div class="bg-green-50 rounded-lg p-4">
				<div class="text-xs text-green-600 uppercase tracking-wide">Actual Production</div>
				<div class="text-lg font-bold text-green-900">
					{formatNumber(projection.actual_yearly_kwh)} kWh/yr
				</div>
			</div>
		</div>

		<!-- Financial metrics -->
		<div>
			<h3 class="text-sm font-medium text-gray-700 mb-3">Financial Projections</h3>
			<dl class="space-y-3">
				<div class="flex justify-between py-2 border-b border-gray-100">
					<dt class="text-sm text-gray-500">System Cost</dt>
					<dd class="text-sm font-medium text-gray-900">
						{formatCurrency(projection.system_cost_usd)}
					</dd>
				</div>
				<div class="flex justify-between py-2 border-b border-gray-100">
					<dt class="text-sm text-gray-500">Annual Savings</dt>
					<dd class="text-sm font-medium text-green-600">
						{formatCurrency(projection.annual_savings_usd)}
					</dd>
				</div>
				<div class="flex justify-between py-2 border-b border-gray-100">
					<dt class="text-sm text-gray-500">Payback Period</dt>
					<dd class="text-sm font-medium text-gray-900">
						{projection.payback_years.toFixed(1)} years
					</dd>
				</div>
				<div class="flex justify-between py-2 border-b border-gray-100">
					<dt class="text-sm text-gray-500">20-Year ROI</dt>
					<dd class="text-sm font-medium {projection.roi_20_years_pct > 0 ? 'text-green-600' : 'text-red-600'}">
						{projection.roi_20_years_pct.toFixed(1)}%
					</dd>
				</div>
				<div class="flex justify-between py-2">
					<dt class="text-sm text-gray-500">Net Present Value</dt>
					<dd class="text-sm font-medium {projection.net_present_value_usd > 0 ? 'text-green-600' : 'text-red-600'}">
						{formatCurrency(projection.net_present_value_usd)}
					</dd>
				</div>
			</dl>
		</div>

		<!-- Visual bar chart for comparison -->
		<div>
			<h3 class="text-sm font-medium text-gray-700 mb-3">Production Comparison</h3>
			<div class="space-y-2">
				<div>
					<div class="flex justify-between text-xs text-gray-500 mb-1">
						<span>Google Estimate</span>
						<span>{formatNumber(projection.google_yearly_kwh)} kWh</span>
					</div>
					<div class="h-4 bg-gray-200 rounded-full overflow-hidden">
						<div
							class="h-full bg-blue-500 rounded-full"
							style="width: 100%"
						></div>
					</div>
				</div>
				<div>
					<div class="flex justify-between text-xs text-gray-500 mb-1">
						<span>Actual Production</span>
						<span>{formatNumber(projection.actual_yearly_kwh)} kWh</span>
					</div>
					<div class="h-4 bg-gray-200 rounded-full overflow-hidden">
						<div
							class="h-full bg-green-500 rounded-full"
							style="width: {(projection.actual_yearly_kwh / projection.google_yearly_kwh) * 100}%"
						></div>
					</div>
				</div>
			</div>
		</div>
	</div>
{:else}
	<div class="text-center py-8 text-gray-500">
		<p>No financial data available</p>
	</div>
{/if}
