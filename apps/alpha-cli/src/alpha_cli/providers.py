"""Provider control plane: capability, configuration, and historical-adapter registry.

This module is the CLI-owned source of truth for providers exposed to operators and the
Workstation.  It reports only credential *names* and whether a non-empty value is present; secret
values never enter a ``ProviderDefinition`` or its JSON projection.
"""

from __future__ import annotations

import importlib.util
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from alpha_data.adapters.alpaca_adapter import AlpacaAdapter
from alpha_data.adapters.base import DataAdapter
from alpha_data.adapters.ccxt_adapter import SUPPORTED_CCXT_EXCHANGES, CCXTAdapter
from alpha_data.adapters.stooq_adapter import StooqAdapter
from alpha_data.adapters.tiingo_adapter import TiingoAdapter
from alpha_data.adapters.yfinance_adapter import YFinanceAdapter

HistoricalAdapterFactory = Callable[..., DataAdapter]
ModuleAvailable = Callable[[str], bool]


@dataclass(frozen=True)
class CredentialStatus:
    """A redacted credential requirement: environment-variable name and presence only."""

    name: str
    present: bool

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "present": self.present}


@dataclass(frozen=True)
class ProviderOption:
    """A finite provider-specific option suitable for a dynamic UI selector."""

    label: str
    choices: tuple[str, ...]
    default: str

    def to_dict(self) -> dict[str, object]:
        return {"label": self.label, "choices": list(self.choices), "default": self.default}


@dataclass(frozen=True)
class ProviderDefinition:
    """One provider's local availability, configuration, capabilities, and limitations."""

    id: str
    label: str
    capabilities: tuple[str, ...]
    network_required: bool
    credential_env: tuple[CredentialStatus, ...]
    options: Mapping[str, ProviderOption]
    limitations: tuple[str, ...]
    asset_classes: tuple[str, ...]
    timeframes: tuple[str, ...]
    research_authority: bool
    budget_tier: str
    installed: bool
    configured: bool
    configuration_state: str
    verification_state: str
    verified_at: str | None
    last_receipt_id: str | None
    granted_capabilities: tuple[str, ...]
    recovery_action: str
    historical_adapter_factory: HistoricalAdapterFactory | None = field(
        default=None, repr=False, compare=False
    )

    def to_dict(self) -> dict[str, object]:
        """Return the stable redacted projection used by CLI and Workstation consumers."""
        return {
            "id": self.id,
            "label": self.label,
            "capabilities": list(self.capabilities),
            "network_required": self.network_required,
            "credential_env": [credential.to_dict() for credential in self.credential_env],
            "options": {name: option.to_dict() for name, option in self.options.items()},
            "limitations": list(self.limitations),
            "asset_classes": list(self.asset_classes),
            "timeframes": list(self.timeframes),
            "research_authority": self.research_authority,
            "budget_tier": self.budget_tier,
            "installed": self.installed,
            "configured": self.configured,
            "configuration_state": self.configuration_state,
            "verification_state": self.verification_state,
            "verified_at": self.verified_at,
            "last_receipt_id": self.last_receipt_id,
            "granted_capabilities": list(self.granted_capabilities),
            "recovery_action": self.recovery_action,
        }


def _module_available(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ModuleNotFoundError, ValueError):
        return False


def _credentials(
    names: tuple[str, ...], environ: Mapping[str, str]
) -> tuple[CredentialStatus, ...]:
    return tuple(
        CredentialStatus(name=name, present=bool(environ.get(name, "").strip())) for name in names
    )


def _definition(
    *,
    provider_id: str,
    label: str,
    capabilities: tuple[str, ...],
    module: str,
    network_required: bool,
    credential_names: tuple[str, ...],
    options: Mapping[str, ProviderOption],
    limitations: tuple[str, ...],
    asset_classes: tuple[str, ...],
    timeframes: tuple[str, ...],
    research_authority: bool,
    budget_tier: str,
    factory: HistoricalAdapterFactory | None,
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    installed = module_available(module)
    credentials = _credentials(credential_names, environ)
    configured = installed and all(credential.present for credential in credentials)
    granted = verification["granted_capabilities"]
    if not isinstance(granted, list | tuple):
        raise RuntimeError("provider verification capabilities must be a sequence")
    if not installed:
        configuration_state = "not_installed"
    elif credential_names and not configured:
        configuration_state = "needs_process_injection"
    elif credential_names:
        configuration_state = "process_injected_unverified"
    else:
        configuration_state = "available_without_credentials"
    recovery_action = str(verification["recovery_action"])
    if configuration_state == "needs_process_injection" and verification["verification_state"] in {
        "unverified",
        "verified",
    }:
        recovery_action = (
            "Use the provider's Keychain launcher before acquisition or a new explicit check."
        )
    return ProviderDefinition(
        id=provider_id,
        label=label,
        capabilities=capabilities,
        network_required=network_required,
        credential_env=credentials,
        options=options,
        limitations=limitations,
        asset_classes=asset_classes,
        timeframes=timeframes,
        research_authority=research_authority,
        budget_tier=budget_tier,
        installed=installed,
        configured=configured,
        configuration_state=configuration_state,
        verification_state=str(verification["verification_state"]),
        verified_at=(str(verification["verified_at"]) if verification["verified_at"] else None),
        last_receipt_id=(
            str(verification["last_receipt_id"]) if verification["last_receipt_id"] else None
        ),
        granted_capabilities=tuple(str(item) for item in granted),
        recovery_action=recovery_action,
        historical_adapter_factory=factory,
    )


def _yfinance_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """Yahoo Finance: an unofficial endpoint, for audit only."""
    return _definition(
        provider_id="yfinance",
        label="Yahoo Finance (yfinance)",
        capabilities=("historical_bars", "corporate_actions"),
        module="yfinance",
        network_required=True,
        credential_names=(),
        options={},
        limitations=(
            "Unofficial public endpoint; availability and throttling are vendor-controlled.",
            "Daily history only in ALPHA; raw prices are reconstructed from adjusted rows.",
            "Index series (^VIX, ^TNX, DX-Y.NYB) are regime context, not tradables.",
        ),
        asset_classes=("stock", "etf", "index"),
        timeframes=("1D",),
        research_authority=False,
        budget_tier="free_audit_only",
        factory=YFinanceAdapter,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _ccxt_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """CCXT: public daily crypto history from a chosen exchange."""
    return _definition(
        provider_id="ccxt",
        label="CCXT Historical Crypto",
        capabilities=("historical_bars",),
        module="ccxt",
        network_required=True,
        credential_names=(),
        options={
            "exchange": ProviderOption(
                label="Exchange",
                choices=SUPPORTED_CCXT_EXCHANGES,
                default="coinbase",
            )
        },
        limitations=(
            "Public daily OHLCV only; exchange retention and rate limits vary.",
            "No corporate actions; the current incomplete UTC candle is excluded.",
        ),
        asset_classes=("crypto",),
        timeframes=("1D",),
        research_authority=True,
        budget_tier="free_public",
        factory=CCXTAdapter,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _stooq_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """Stooq: provider-adjusted stock and ETF history, for audit only."""
    return _definition(
        provider_id="stooq",
        label="Stooq",
        capabilities=("historical_bars",),
        module="alpha_data.adapters.stooq_adapter",
        network_required=True,
        credential_names=(),
        options={},
        limitations=(
            "Provider-adjusted prices with no separate corporate-action history.",
            "The public CSV endpoint can be blocked by anti-bot or per-IP gates.",
        ),
        asset_classes=("stock", "etf"),
        timeframes=("1D",),
        research_authority=False,
        budget_tier="free_audit_only",
        factory=StooqAdapter,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _tiingo_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """Tiingo: end-of-day stock and ETF history."""
    return _definition(
        provider_id="tiingo",
        label="Tiingo End-of-Day",
        capabilities=("historical_bars", "corporate_actions"),
        module="alpha_data.adapters.tiingo_adapter",
        network_required=True,
        credential_names=("ALPHA_TIINGO_API_KEY",),
        options={
            "asset_class": ProviderOption(
                label="Asset class",
                choices=("stock", "etf"),
                default="stock",
            )
        },
        limitations=(
            "Internal-use EOD data; the free tier is limited to 500 unique symbols per month.",
            "Daily research only; provider data is never called directly from the browser.",
        ),
        asset_classes=("stock", "etf"),
        timeframes=("1D",),
        research_authority=True,
        budget_tier="free_500_symbols",
        factory=TiingoAdapter,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _alpaca_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """Alpaca's free plan: an interim, not-yet-confirmed stock source (ADR-0047)."""
    return _definition(
        provider_id="alpaca",
        label="Alpaca Market Data (free plan)",
        capabilities=("historical_bars", "corporate_actions"),
        module="alpha_data.adapters.alpaca_adapter",
        network_required=True,
        credential_names=("APCA_API_KEY_ID", "APCA_API_SECRET_KEY"),
        options={
            "asset_class": ProviderOption(
                label="Asset class",
                choices=("stock", "etf"),
                default="stock",
            )
        },
        limitations=(
            "Free Basic plan: SIP daily history since 2016, 200 calls a minute; "
            "personal, non-commercial use only; never redistribute.",
            "Interim, not yet confirmed: not the authoritative stock source (ADR-0017); "
            "never replaces Tiingo data.",
        ),
        asset_classes=("stock", "etf"),
        timeframes=("1D",),
        research_authority=False,
        budget_tier="free_basic",
        factory=AlpacaAdapter,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _binance_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """Binance: public market data only, never execution."""
    return _definition(
        provider_id="binance",
        label="Binance Native Market Data + Local Sandbox Paper",
        capabilities=(
            "crypto_market_bars",
            "crypto_trades",
            "crypto_aggregate_trades",
            "crypto_book_snapshots",
            "live_bars",
            "live_quotes",
        ),
        module="nautilus_trader.adapters.binance",
        network_required=True,
        credential_names=(),
        options={},
        limitations=(
            "Native public archives/REST are the CEX spot/futures history authority; spot, "
            "USD-M, and COIN-M identities remain distinct.",
            "Public Binance market data only; ALPHA never constructs Binance execution.",
        ),
        asset_classes=("crypto",),
        timeframes=("live", "1D"),
        research_authority=False,
        budget_tier="free_public",
        factory=None,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _bybit_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """Bybit: public derivatives and options data."""
    return _definition(
        provider_id="bybit",
        label="Bybit Public Derivatives and Options",
        capabilities=(
            "crypto_funding",
            "crypto_open_interest",
            "crypto_long_short_ratio",
            "crypto_mark_bars",
            "crypto_index_bars",
            "crypto_premium_bars",
            "crypto_option_instruments",
            "crypto_option_quotes",
            "crypto_historical_volatility",
        ),
        module="alpha_data.crypto.providers.bybit",
        network_required=True,
        credential_names=(),
        options={},
        limitations=(
            "Public market data only; no Bybit account, credential, order, or execution path.",
            "Family-scoped authority for advanced derivatives/options only; venue prices, "
            "linear/inverse units, and USD/USDT/USDC identities remain distinct.",
            "Historical volatility is hourly and provider-limited; option chains are "
            "point-in-time snapshots, not reconstructed history.",
        ),
        asset_classes=("crypto",),
        timeframes=("5m", "1h", "1D", "snapshot"),
        research_authority=True,
        budget_tier="free_public",
        factory=None,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _coingecko_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """CoinGecko: asset identity and market reference."""
    return _definition(
        provider_id="coingecko",
        label="CoinGecko Demo Asset and Market Reference",
        capabilities=("crypto_asset_metadata", "crypto_market_reference"),
        module="alpha_data.crypto.providers.coingecko",
        network_required=True,
        credential_names=("ALPHA_COINGECKO_API_KEY",),
        options={},
        limitations=(
            "Asset identity and broad market reference only; never execution-price evidence.",
            "Demo quotas apply; detailed metadata is limited to tracked or requested assets.",
        ),
        asset_classes=("crypto",),
        timeframes=("1D", "snapshot"),
        research_authority=True,
        budget_tier="free_demo",
        factory=None,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _geckoterminal_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """GeckoTerminal: public DEX pool data."""
    return _definition(
        provider_id="geckoterminal",
        label="GeckoTerminal Public DEX Data",
        capabilities=("crypto_dex_pools", "crypto_dex_ohlcv", "crypto_dex_transactions"),
        module="alpha_data.crypto.providers.geckoterminal",
        network_required=True,
        credential_names=(),
        options={},
        limitations=(
            "Keyless public pool observations are manipulable and require explicit quality checks.",
            "Only reviewed networks and exact owner-requested pool history are acquired; "
            "the immutable receipt records the pool and no all-pool mirror exists.",
        ),
        asset_classes=("crypto",),
        timeframes=("1m", "1h", "1D", "snapshot"),
        research_authority=True,
        budget_tier="free_public",
        factory=None,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _coinmetrics_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """Coin Metrics: community network data."""
    return _definition(
        provider_id="coinmetrics",
        label="Coin Metrics Community Network Data",
        capabilities=("crypto_onchain_metrics",),
        module="alpha_data.crypto.providers.coinmetrics",
        network_required=True,
        credential_names=(),
        options={},
        limitations=(
            "Community catalog availability is authoritative; unsupported metrics fail closed.",
            "Provider status and revisions are preserved; reference metrics do not replace "
            "CoinGecko.",
        ),
        asset_classes=("crypto",),
        timeframes=("1D",),
        research_authority=True,
        budget_tier="free_community",
        factory=None,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def _defillama_definition(
    environ: Mapping[str, str],
    module_available: ModuleAvailable,
    verification: Mapping[str, object],
) -> ProviderDefinition:
    """DefiLlama: chain TVL as a supplemental research family."""
    return _definition(
        provider_id="defillama",
        label="DefiLlama Chain TVL",
        capabilities=("crypto_defi_tvl",),
        module="alpha_data.crypto.providers.defillama",
        network_required=True,
        credential_names=(),
        options={},
        limitations=(
            "Keyless public API; one chain-day TVL series per request; supplemental research "
            "family only (ADR-0036), never validation or execution-price evidence.",
            "A day's TVL is available only after that UTC day closes.",
        ),
        asset_classes=("crypto",),
        timeframes=("1D",),
        research_authority=True,
        budget_tier="free_public",
        factory=None,
        environ=environ,
        module_available=module_available,
        verification=verification,
    )


def provider_definitions(
    *,
    environ: Mapping[str, str] | None = None,
    module_available: ModuleAvailable = _module_available,
    data_dir: Path | None = None,
) -> tuple[ProviderDefinition, ...]:
    """Build the registry against current local packages and environment configuration."""
    env = os.environ if environ is None else environ  # noqa: TID251
    from alpha_cli.provider_readiness import last_check_status

    def verification(provider_id: str) -> Mapping[str, object]:
        if data_dir is None:
            return {
                "verification_state": "unverified",
                "verified_at": None,
                "last_receipt_id": None,
                "granted_capabilities": [],
                "recovery_action": "Run an explicit provider check from the Readiness Center.",
            }
        return last_check_status(data_dir, provider_id)

    providers = (
        _yfinance_definition(env, module_available, verification("yfinance")),
        _ccxt_definition(env, module_available, verification("ccxt")),
        _stooq_definition(env, module_available, verification("stooq")),
        _tiingo_definition(env, module_available, verification("tiingo")),
        _alpaca_definition(env, module_available, verification("alpaca")),
        _binance_definition(env, module_available, verification("binance")),
        _bybit_definition(env, module_available, verification("bybit")),
        _coingecko_definition(env, module_available, verification("coingecko")),
        _geckoterminal_definition(env, module_available, verification("geckoterminal")),
        _coinmetrics_definition(env, module_available, verification("coinmetrics")),
        _defillama_definition(env, module_available, verification("defillama")),
    )
    if len(ids := [provider.id for provider in providers]) != len(set(ids)):
        raise RuntimeError(f"duplicate provider ids: {ids}")
    return providers


def providers_with_capability(
    capability: str, providers: Sequence[ProviderDefinition] | None = None
) -> tuple[ProviderDefinition, ...]:
    """Filter providers by an exact capability identifier, preserving registry order."""
    source = provider_definitions() if providers is None else providers
    return tuple(provider for provider in source if capability in provider.capabilities)


def historical_adapter_factories() -> dict[str, HistoricalAdapterFactory]:
    """Return the data-command adapter choices derived solely from the provider registry."""
    return {
        provider.id: provider.historical_adapter_factory
        for provider in providers_with_capability("historical_bars")
        if provider.historical_adapter_factory is not None
    }


def provider_catalog(*, data_dir: Path | None = None) -> list[dict[str, Any]]:
    """Redacted JSON-ready provider catalog."""
    return [provider.to_dict() for provider in provider_definitions(data_dir=data_dir)]


def provider_option_choices(provider_id: str, option_name: str) -> tuple[str, ...]:
    """Resolve a finite option from the registry; fail loud on an internal unknown option."""
    provider = next((item for item in provider_definitions() if item.id == provider_id), None)
    if provider is None or option_name not in provider.options:
        raise RuntimeError(f"unknown provider option {provider_id}.{option_name}")
    return provider.options[option_name].choices
