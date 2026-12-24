"""Expense analysis service for detecting patterns and anomalies.

This module provides expense insight generation including recurring charge
detection and high-value transaction anomaly detection.
"""

from __future__ import annotations

import logging
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, cast

from bankstatements_core.domain import Transaction, dicts_to_transactions
from bankstatements_core.domain.currency import strip_currency_symbols
from bankstatements_core.services.date_parser import DateParserService

logger = logging.getLogger(__name__)

_date_parser_service = DateParserService()


def _tx_date(tx: Transaction) -> datetime:
    """Parse a transaction date, using its statement_year hint for yearless dates."""
    return _date_parser_service.parse_transaction_date_with_statement_year(
        tx.date, tx.additional_fields
    )


# Credit-card descriptions carry a unique per-transaction authorisation
# reference ("... Ref: 7427988..."). Everything from "Ref:" onward is volatile
# and must be removed before grouping, or the same vendor never groups.
_REF_SUFFIX_RE = re.compile(r"\s+Ref:.*$", re.IGNORECASE)

# (lower_days, upper_days, label, periods_per_year)
_FREQUENCY_BANDS: list[tuple[int, int, str, float]] = [
    (5, 9, "weekly", 52.0),
    (12, 16, "fortnightly", 26.0),
    (25, 35, "monthly", 12.0),
    (82, 97, "quarterly", 4.0),
    (355, 375, "annual", 1.0),
]

_SUBSCRIPTION_KEYWORDS = {
    "netflix",
    "spotify",
    "disney",
    "apple one",
    "apple music",
    "apple tv",
    "amazon prime",
    "youtube premium",
    "youtube music",
    "hbo",
    "paramount",
    "deezer",
    "tidal",
    "pandora",
    "duolingo",
    "dropbox",
    "icloud",
    "microsoft 365",
    "office 365",
    "google one",
    "adobe",
    "canva",
    "notion",
    "slack",
    "zoom",
    "chatgpt",
    "openai",
    "linkedin premium",
    "github",
}


def _classify_frequency(avg_interval: float) -> str | None:
    for low, high, label, _ in _FREQUENCY_BANDS:
        if low <= avg_interval <= high:
            return label
    return None


def _periods_per_year(frequency: str) -> float:
    for _, _, label, periods in _FREQUENCY_BANDS:
        if label == frequency:
            return periods
    return 12.0


def _is_subscription(description: str, frequency: str) -> bool:
    if frequency not in ("monthly", "annual", "weekly", "fortnightly"):
        return False
    desc_lower = description.lower()
    return any(kw in desc_lower for kw in _SUBSCRIPTION_KEYWORDS)


def _compute_confidence(
    intervals: list[int],
    amount_floats: list[float],
    avg_interval: float,
    avg_amount: float,
) -> float:
    interval_cv = (
        statistics.stdev(intervals) / avg_interval
        if len(intervals) > 1 and avg_interval > 0
        else 0.0
    )
    amount_cv = (
        statistics.stdev(amount_floats) / avg_amount
        if len(amount_floats) > 1 and avg_amount > 0
        else 0.0
    )
    occurrence_boost = min(len(intervals) / 12.0, 1.0) * 0.1
    raw = 1.0 - interval_cv * 0.5 - amount_cv * 0.5 + occurrence_boost
    return round(max(0.0, min(1.0, raw)), 2)


class ExpenseAnalysisService:
    """
    Service for analyzing expenses and generating insights.

    Detects patterns in transactions including:
    - Recurring charges (subscriptions, monthly bills)
    - High-value transaction anomalies (statistical outliers)

    Example:
        >>> service = ExpenseAnalysisService()
        >>> transactions = [
        ...     {"Date": "01 Jan 2023", "Details": "Netflix", "Debit €": "15.99", ...},
        ...     {"Date": "31 Jan 2023", "Details": "Netflix", "Debit €": "15.99", ...},
        ... ]
        >>> insights = service.analyze(transactions)
        >>> print(insights["insights"]["recurring_charges"])
    """

    def __init__(self, recurring_intelligence: bool = True) -> None:
        """Initialize expense analysis service.

        Args:
            recurring_intelligence: When True (default), recurring charges include
                multi-frequency detection (weekly/fortnightly/monthly/quarterly/annual),
                next expected date, annualised cost, amount variation, first/last
                occurrence, subscription detection, and confidence scoring.
                When False, only monthly charges are detected with the basic field set.
        """
        self.recurring_intelligence = recurring_intelligence

    def analyze(self, transactions: list[dict]) -> dict[str, Any]:
        """
        Analyze transactions and generate expense insights.

        Args:
            transactions: List of transaction dictionaries

        Returns:
            Dictionary with expense insights containing:
            - summary: Description text
            - generated_at: ISO timestamp of generation
            - total_transactions_analyzed: Number of transactions
            - insights: {
                recurring_charges: list[dict],
                high_value_transactions: list[dict],
                statistics: dict
              }

        Note:
            Returns empty insights on error (logs warning, doesn't fail).
        """
        try:
            if not transactions:
                logger.info("No transactions to analyze")
                return self._empty_insights()

            logger.info("Analyzing %s transactions", len(transactions))

            # Convert to domain objects at boundary for type-safe operations
            tx_objects = dicts_to_transactions(transactions)

            # Calculate statistics first (needed for anomaly detection)
            statistics_data = self._calculate_statistics(tx_objects)

            # Detect patterns
            recurring_charges = self._detect_recurring_charges(tx_objects)
            high_value_txns = self._detect_high_value_transactions(
                tx_objects, statistics_data
            )
            repeated_vendors = self._detect_repeated_vendors(tx_objects)

            return {
                "summary": "Expense Analysis Report",
                "generated_at": datetime.now().isoformat(),
                "total_transactions_analyzed": len(transactions),
                "insights": {
                    "recurring_charges": recurring_charges,
                    "high_value_transactions": high_value_txns,
                    "repeated_vendors": repeated_vendors,
                    "statistics": statistics_data,
                },
            }

        except Exception as e:
            # Unexpected errors: log warning and return empty insights
            logger.warning(
                "Expense analysis failed: %s. Returning empty insights.",
                e,
                exc_info=True,
            )
            return self._empty_insights(error=str(e))

    def _detect_recurring_charges(
        self, tx_objects: list[Transaction]
    ) -> list[dict[str, Any]]:
        """
        Detect recurring charges using exact description matching.

        A recurring charge is identified when:
        - Same vendor (normalised description) appears 2+ times
        - Volatile credit-card "Ref:" suffixes are stripped before matching
        - Intervals fall within a recognised frequency band

        Args:
            tx_objects: List of Transaction domain objects

        Returns:
            List of recurring charge dicts with metadata
        """
        # Group transactions by normalised vendor key (strips volatile "Ref:"
        # suffix so the same vendor groups across credit-card transactions).
        groups = self._group_by_vendor_key(tx_objects)

        recurring = []
        for txs in groups.values():
            description = self._representative_description(txs)
            entry = self._build_recurring_entry(description, txs)
            if entry is not None:
                recurring.append(entry)

        logger.info("Detected %s recurring charges", len(recurring))
        return recurring

    def _build_recurring_entry(
        self, description: str, txs: list[Transaction]
    ) -> dict[str, Any] | None:
        """Build a single recurring charge entry, or return None if not recurring."""
        if len(txs) < 2:
            return None
        validated = self._validate_recurring_group(description, txs)
        if validated is None:
            return None
        txs_sorted, amounts, intervals, avg_amount, avg_interval, frequency = validated

        tx_list = [
            {
                "date": tx.date,
                "amount": round(float(self._get_transaction_amount(tx) or 0), 2),
            }
            for tx in txs_sorted
        ]

        if not self.recurring_intelligence:
            if frequency != "monthly":
                return None
            return {
                "description": description,
                "average_amount": round(float(avg_amount), 2),
                "frequency": "monthly",
                "occurrences": len(txs_sorted),
                "transactions": tx_list,
                "average_interval_days": round(avg_interval, 1),
            }

        return self._build_enriched_entry(
            description,
            txs_sorted,
            amounts,
            intervals,
            avg_amount,
            avg_interval,
            frequency,
            tx_list,
        )

    def _validate_recurring_group(
        self, description: str, txs: list[Transaction]
    ) -> tuple[list[Transaction], list[Any], list[int], Any, float, str] | None:
        """Validate and extract components needed to build a recurring entry.

        Returns (txs_sorted, amounts, intervals, avg_amount, avg_interval, frequency)
        or None if the group does not qualify as recurring.

        Precondition: len(txs) >= 2.
        """
        try:
            txs_sorted = sorted(
                txs,
                key=_tx_date,
            )
        except (ValueError, TypeError) as e:
            logger.warning("Failed to sort transactions for %s: %s", description, e)
            return None

        amounts = [
            a
            for tx in txs_sorted
            for a in [self._get_transaction_amount(tx)]
            if a is not None and a > 0
        ]
        if len(amounts) < 2:
            return None

        avg_amount = sum(amounts) / len(amounts)
        if not all(
            abs(float(a) - float(avg_amount)) <= float(avg_amount) * 0.05
            for a in amounts
        ):
            return None

        intervals = self._calculate_intervals(txs_sorted)
        if not intervals:
            return None

        avg_interval = sum(intervals) / len(intervals)
        frequency = _classify_frequency(avg_interval)
        if frequency is None:
            return None

        return txs_sorted, amounts, intervals, avg_amount, avg_interval, frequency

    def _calculate_intervals(self, txs_sorted: list[Transaction]) -> list[int]:
        """Return positive day-gaps between consecutive sorted transactions."""
        intervals = []
        for i in range(1, len(txs_sorted)):
            try:
                date1 = _tx_date(txs_sorted[i - 1])
                date2 = _tx_date(txs_sorted[i])
                delta = (date2 - date1).days
                if delta > 0:
                    intervals.append(delta)
            except (ValueError, TypeError, AttributeError) as e:
                logger.warning("Failed to calculate interval: %s", e)
        return intervals

    def _build_enriched_entry(  # noqa: PLR0913
        self,
        description: str,
        txs_sorted: list[Transaction],
        amounts: list[Any],
        intervals: list[int],
        avg_amount: Any,
        avg_interval: float,
        frequency: str,
        tx_list: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Build the intelligence-enriched recurring charge dict."""
        amount_floats = [float(a) for a in amounts]
        amount_variation = (
            round(statistics.stdev(amount_floats), 2) if len(amount_floats) > 1 else 0.0
        )
        annualised_cost = round(float(avg_amount) * _periods_per_year(frequency), 2)
        confidence = _compute_confidence(
            intervals, amount_floats, avg_interval, float(avg_amount)
        )
        last_date = _tx_date(txs_sorted[-1])
        next_expected = (last_date + timedelta(days=round(avg_interval))).strftime(
            "%d %b %Y"
        )
        return {
            "description": description,
            "frequency": frequency,
            "average_amount": round(float(avg_amount), 2),
            "amount_variation": amount_variation,
            "first_occurrence": txs_sorted[0].date,
            "last_occurrence": txs_sorted[-1].date,
            "annualised_cost": annualised_cost,
            "next_expected": next_expected,
            "is_subscription": _is_subscription(description, frequency),
            "confidence": confidence,
            "occurrences": len(txs_sorted),
            "transactions": tx_list,
            "average_interval_days": round(avg_interval, 1),
        }

    def _detect_high_value_transactions(
        self, tx_objects: list[Transaction], statistics_data: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """
        Detect high-value transaction anomalies using statistical methods.

        Identifies transactions where amount > mean + 2*std_dev.

        Args:
            tx_objects: List of Transaction domain objects
            statistics_data: Pre-calculated statistics (mean, std_dev)

        Returns:
            List of high-value transaction dicts with deviation info
        """
        mean = statistics_data.get("mean_transaction_amount", 0)
        std_dev = statistics_data.get("std_dev", 0)

        if std_dev == 0:
            logger.info("Standard deviation is 0, no outliers possible")
            return []

        threshold = mean + 2 * std_dev
        high_value = []

        for tx in tx_objects:
            amount = self._get_transaction_amount(tx)
            if amount is None or amount <= 0:
                continue

            amount_float = float(amount)
            if amount_float > threshold:
                # std_dev > 0 guaranteed by early return above
                std_dev_from_mean = (amount_float - mean) / std_dev
                high_value.append(
                    {
                        "date": tx.date,
                        "description": tx.details,
                        "amount": round(amount_float, 2),
                        "std_dev_from_mean": round(std_dev_from_mean, 2),
                        "is_outlier": True,
                    }
                )

        # Sort by amount descending
        high_value.sort(key=lambda x: x["amount"], reverse=True)

        logger.info("Detected %s high-value outliers", len(high_value))
        return high_value

    def _detect_repeated_vendors(
        self, tx_objects: list[Transaction]
    ) -> list[dict[str, Any]]:
        """
        Detect vendors/companies with multiple transactions (2+).

        Groups transactions by normalised vendor key (volatile credit-card
        "Ref:" suffixes stripped), regardless of amount variance or date
        intervals. Useful for identifying all companies you've transacted with
        more than once.

        Args:
            tx_objects: List of Transaction domain objects

        Returns:
            List of vendor dicts with transaction details, sorted by total spent
        """
        # Group transactions by normalised vendor key (strips volatile "Ref:"
        # suffix so the same vendor groups across credit-card transactions).
        groups = self._group_by_vendor_key(tx_objects)

        repeated = []
        for txs in groups.values():
            if len(txs) < 2:
                continue  # Need at least 2 transactions

            description = self._representative_description(txs)

            # Sort by date for chronological ordering
            try:
                txs_sorted = sorted(
                    txs,
                    key=_tx_date,
                )
            except (ValueError, TypeError) as e:
                logger.warning("Failed to sort transactions for %s: %s", description, e)
                txs_sorted = txs  # Use unsorted if date parsing fails

            # Extract amounts, split by direction (debit = money out, credit = in)
            amounts = []
            total_debit = 0.0
            total_credit = 0.0
            tx_entries = []
            for tx in txs_sorted:
                amount = self._get_transaction_amount(tx)
                if amount is None or amount <= 0:
                    continue
                amt = float(amount)
                amounts.append(amt)
                direction = "credit" if tx.is_credit() else "debit"
                if direction == "credit":
                    total_credit += amt
                else:
                    total_debit += amt
                tx_entries.append(
                    {"date": tx.date, "amount": round(amt, 2), "direction": direction}
                )

            if not amounts:
                continue  # Skip if no valid amounts

            repeated.append(
                {
                    "description": description,
                    "transaction_count": len(txs_sorted),
                    "total_debit": round(total_debit, 2),
                    "total_credit": round(total_credit, 2),
                    "average_amount": round(sum(amounts) / len(amounts), 2),
                    "min_amount": round(min(amounts), 2),
                    "max_amount": round(max(amounts), 2),
                    "transactions": tx_entries,
                }
            )

        # Sort by total activity (debit + credit) descending
        repeated.sort(
            key=lambda x: cast(float, x["total_debit"])
            + cast(float, x["total_credit"]),
            reverse=True,
        )

        logger.info("Detected %s repeated vendors", len(repeated))
        return repeated

    def _calculate_statistics(self, tx_objects: list[Transaction]) -> dict[str, Any]:
        """
        Calculate basic statistics for transaction amounts.

        Args:
            tx_objects: List of Transaction domain objects

        Returns:
            Dictionary with mean, median, std_dev, totals
        """
        amounts = []
        total_debits = Decimal("0")
        total_credits = Decimal("0")

        for tx in tx_objects:
            amount = self._get_transaction_amount(tx)
            if amount is not None and amount > 0:
                amounts.append(float(amount))

                # Track debits and credits separately
                if tx.is_debit():
                    total_debits += amount
                elif tx.is_credit():
                    total_credits += amount

        if not amounts:
            return {
                "mean_transaction_amount": 0.0,
                "median_transaction_amount": 0.0,
                "std_dev": 0.0,
                "total_debits": 0.0,
                "total_credits": 0.0,
            }

        return {
            "mean_transaction_amount": round(statistics.mean(amounts), 2),
            "median_transaction_amount": round(statistics.median(amounts), 2),
            "std_dev": round(statistics.stdev(amounts), 2) if len(amounts) > 1 else 0.0,
            "total_debits": round(float(total_debits), 2),
            "total_credits": round(float(total_credits), 2),
        }

    def _group_similar_descriptions(
        self, tx_objects: list[Transaction]
    ) -> dict[str, list[Transaction]]:
        """
        Group transactions by normalized description.

        Args:
            tx_objects: List of Transaction domain objects

        Returns:
            Dictionary mapping normalized description to list of transactions
        """
        groups: dict[str, list[Transaction]] = defaultdict(list)

        for tx in tx_objects:
            normalized = self._normalize_description(tx.details)
            if normalized:  # Only group non-empty descriptions
                groups[normalized].append(tx)

        return groups

    def _normalize_description(self, description: str) -> str:
        """
        Normalize description for comparison.

        Converts to lowercase and strips whitespace for consistent matching.

        Args:
            description: Raw transaction description

        Returns:
            Normalized description string
        """
        if not description:
            return ""
        return description.lower().strip()

    def _vendor_key(self, description: str) -> str:
        """Return a stable grouping key for a vendor description.

        Strips the volatile credit-card "Ref:" suffix, collapses internal
        whitespace, and lowercases so the same vendor groups across
        transactions. Bank descriptions (no "Ref:") are only whitespace-
        normalised and lowercased.

        Args:
            description: Raw transaction description

        Returns:
            Normalised vendor key, or "" when the description is empty
        """
        if not description:
            return ""
        stripped = _REF_SUFFIX_RE.sub("", description)
        return re.sub(r"\s+", " ", stripped).strip().lower()

    @staticmethod
    def _representative_description(txs: list[Transaction]) -> str:
        """Pick a clean, human-readable description for a group.

        Strips the volatile "Ref:" suffix from each raw description (preserving
        original case) then returns the most common result, so display text is
        readable and free of per-transaction reference noise. Ties resolve to
        the first-seen value.
        """
        counts = Counter(
            _REF_SUFFIX_RE.sub("", tx.details).strip() for tx in txs if tx.details
        )
        return counts.most_common(1)[0][0] if counts else ""

    def _group_by_vendor_key(
        self, tx_objects: list[Transaction]
    ) -> dict[str, list[Transaction]]:
        """Group transactions by normalised vendor key (skips empty keys)."""
        groups: dict[str, list[Transaction]] = defaultdict(list)
        for tx in tx_objects:
            key = self._vendor_key(tx.details)
            if key:
                groups[key].append(tx)
        return groups

    def _get_transaction_amount(self, tx: Transaction) -> Decimal | None:
        """
        Extract transaction amount as Decimal.

        Handles both debit and credit transactions, returns absolute value.

        Args:
            tx: Transaction domain object

        Returns:
            Decimal amount or None if not parseable
        """
        try:
            if tx.is_debit() and tx.debit:
                amount = abs(Decimal(self._clean_amount_string(tx.debit)))
                return amount if self._is_sane_amount(amount) else None
            if tx.is_credit() and tx.credit:
                amount = abs(Decimal(self._clean_amount_string(tx.credit)))
                return amount if self._is_sane_amount(amount) else None
        except (ArithmeticError, ValueError, AttributeError):
            return None
        return None

    @staticmethod
    def _is_sane_amount(amount: Decimal) -> bool:
        """Reject non-finite and absurd magnitudes (> 10^15) that overflow sums."""
        return amount.is_finite() and amount.adjusted() <= 15

    def _clean_amount_string(self, amount: str) -> str:
        """
        Clean amount string for Decimal conversion.

        Removes currency symbols, spaces, and other non-numeric characters.

        Args:
            amount: Amount string to clean

        Returns:
            Cleaned string suitable for Decimal conversion
        """
        if not amount:
            return "0"

        cleaned = strip_currency_symbols(amount).strip()
        return cleaned if cleaned else "0"

    def _empty_insights(self, error: str | None = None) -> dict[str, Any]:
        """
        Return empty insights structure for error cases.

        Args:
            error: Optional error message

        Returns:
            Empty insights dictionary
        """
        result: dict[str, Any] = {
            "summary": "Expense Analysis Report",
            "generated_at": datetime.now().isoformat(),
            "total_transactions_analyzed": 0,
            "insights": {
                "recurring_charges": [],
                "high_value_transactions": [],
                "repeated_vendors": [],
                "statistics": {},
            },
        }
        if error:
            result["error"] = error
        return result
