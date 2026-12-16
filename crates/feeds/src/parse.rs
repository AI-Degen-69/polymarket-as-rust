use core_types::{DecimalFracPolicy, OrderSide, Outcome, ParseDecimalError, parse_decimal_scaled};
use serde::Deserialize;

use crate::error::FeedError;

/// Integer fixed-point multiplier for 8-decimal Binance prices and quantities (`1.00000000 = 100_000_000`).
pub const E8_SCALE: u64 = 100_000_000;

/// Integer fixed-point multiplier for 6-decimal Polymarket prices and shares (`1.000000 = 1_000_000`).
pub const E6_SCALE: u64 = 1_000_000;

/// Parses a non-negative ASCII decimal string into integer `10^8`-scaled units (e.g., Binance `@bookTicker`/`@aggTrade`).
pub fn parse_decimal_e8(bytes: &[u8]) -> Result<u64, ParseDecimalError> {
    parse_decimal_scaled(bytes, 8, E8_SCALE, DecimalFracPolicy::Strict)
}

/// Parses a non-negative ASCII decimal into integer `10^6`-scaled micro-units, allowing extra trailing `'0'` padding.
pub fn parse_decimal_micro_flexible(bytes: &[u8]) -> Result<u64, ParseDecimalError> {
    parse_decimal_scaled(bytes, 6, E6_SCALE, DecimalFracPolicy::AllowTrailingZeros)
}

/// Parses an RFC 3339 timestamp string into non-negative Unix milliseconds.
pub fn parse_rfc3339_ms(raw: &str) -> Result<u64, FeedError> {
    let dt = chrono::DateTime::parse_from_rfc3339(raw.trim()).map_err(|e| {
        FeedError::TimestampParse {
            raw: raw.to_string(),
            detail: e.to_string(),
        }
    })?;
    let ms = dt.timestamp_millis();
    u64::try_from(ms).map_err(|_| FeedError::TimestampParse {
        raw: raw.to_string(),
        detail: format!("negative Unix timestamp ({ms} ms)"),
    })
}

/// Maps Polymarket outcome labels (`"Up"`, `"Yes"`, `"Down"`, `"No"`) case-insensitively.
#[must_use]
pub fn parse_outcome_label(label: &str) -> Option<Outcome> {
    if label.trim().eq_ignore_ascii_case("up") || label.trim().eq_ignore_ascii_case("yes") {
        Some(Outcome::Up)
    } else if label.trim().eq_ignore_ascii_case("down") || label.trim().eq_ignore_ascii_case("no") {
        Some(Outcome::Down)
    } else {
        None
    }
}

/// Maps Polymarket order side strings (`"BUY"`, `"SELL"`) case-insensitively.
#[must_use]
pub fn parse_order_side(raw: &str) -> Option<OrderSide> {
    if raw.trim().eq_ignore_ascii_case("buy") || raw.trim().eq_ignore_ascii_case("bid") {
        Some(OrderSide::Buy)
    } else if raw.trim().eq_ignore_ascii_case("sell") || raw.trim().eq_ignore_ascii_case("ask") {
        Some(OrderSide::Sell)
    } else {
        None
    }
}

/// Deserializes an optional JSON field encoded as a `u64`, string integer, or `null`.
pub(crate) fn de_opt_string_or_u64<'de, D>(deserializer: D) -> Result<Option<u64>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum OptStringOrInt {
        Null,
        Num(u64),
        Text(String),
    }

    match Option::<OptStringOrInt>::deserialize(deserializer)? {
        None | Some(OptStringOrInt::Null) => Ok(None),
        Some(OptStringOrInt::Num(v)) => Ok(Some(v)),
        Some(OptStringOrInt::Text(s)) => {
            let trimmed = s.trim();
            if trimmed.is_empty() {
                Ok(None)
            } else {
                trimmed
                    .parse::<u64>()
                    .map(Some)
                    .map_err(serde::de::Error::custom)
            }
        }
    }
}

/// Deserializes optional handover metadata (`seq`) leniently: malformed values yield `Ok(None)`
/// instead of rejecting valid market payloads.
pub(crate) fn de_opt_lenient_u64<'de, D>(deserializer: D) -> Result<Option<u64>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    struct LenientU64Visitor;

    impl<'de> serde::de::Visitor<'de> for LenientU64Visitor {
        type Value = Option<u64>;

        fn expecting(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            formatter.write_str("optional u64 or numeric string")
        }

        fn visit_none<E>(self) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_unit<E>(self) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_some<D2>(self, deserializer: D2) -> Result<Self::Value, D2::Error>
        where
            D2: serde::Deserializer<'de>,
        {
            deserializer.deserialize_any(self)
        }

        fn visit_u64<E>(self, v: u64) -> Result<Self::Value, E> {
            Ok(Some(v))
        }

        fn visit_i64<E>(self, v: i64) -> Result<Self::Value, E> {
            Ok(u64::try_from(v).ok())
        }

        fn visit_f64<E>(self, _v: f64) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_bool<E>(self, _v: bool) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_str<E>(self, v: &str) -> Result<Self::Value, E> {
            Ok(v.trim().parse::<u64>().ok())
        }

        fn visit_seq<A>(self, mut seq: A) -> Result<Self::Value, A::Error>
        where
            A: serde::de::SeqAccess<'de>,
        {
            while seq.next_element::<serde::de::IgnoredAny>()?.is_some() {}
            Ok(None)
        }

        fn visit_map<A>(self, mut map: A) -> Result<Self::Value, A::Error>
        where
            A: serde::de::MapAccess<'de>,
        {
            while map
                .next_entry::<serde::de::IgnoredAny, serde::de::IgnoredAny>()?
                .is_some()
            {}
            Ok(None)
        }
    }

    deserializer.deserialize_option(LenientU64Visitor)
}

/// Deserializes optional handover metadata (`epoch`) leniently: empty strings or malformed
/// non-string values yield `Ok(None)` instead of rejecting valid market payloads.
pub(crate) fn de_opt_lenient_epoch<'de: 'a, 'a, D>(
    deserializer: D,
) -> Result<Option<std::borrow::Cow<'a, str>>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    struct LenientEpochVisitor;

    impl<'de> serde::de::Visitor<'de> for LenientEpochVisitor {
        type Value = Option<std::borrow::Cow<'de, str>>;

        fn expecting(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            formatter.write_str("optional non-empty epoch string")
        }

        fn visit_none<E>(self) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_unit<E>(self) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_some<D2>(self, deserializer: D2) -> Result<Self::Value, D2::Error>
        where
            D2: serde::Deserializer<'de>,
        {
            deserializer.deserialize_any(self)
        }

        fn visit_borrowed_str<E>(self, v: &'de str) -> Result<Self::Value, E> {
            let trimmed = v.trim();
            if trimmed.is_empty() {
                Ok(None)
            } else {
                Ok(Some(std::borrow::Cow::Borrowed(trimmed)))
            }
        }

        fn visit_str<E>(self, v: &str) -> Result<Self::Value, E> {
            let trimmed = v.trim();
            if trimmed.is_empty() {
                Ok(None)
            } else {
                Ok(Some(std::borrow::Cow::Owned(trimmed.to_owned())))
            }
        }

        fn visit_string<E>(self, v: String) -> Result<Self::Value, E> {
            let trimmed = v.trim();
            if trimmed.is_empty() {
                Ok(None)
            } else if trimmed.len() == v.len() {
                Ok(Some(std::borrow::Cow::Owned(v)))
            } else {
                Ok(Some(std::borrow::Cow::Owned(trimmed.to_owned())))
            }
        }

        fn visit_u64<E>(self, _v: u64) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_i64<E>(self, _v: i64) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_f64<E>(self, _v: f64) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_bool<E>(self, _v: bool) -> Result<Self::Value, E> {
            Ok(None)
        }

        fn visit_seq<A>(self, mut seq: A) -> Result<Self::Value, A::Error>
        where
            A: serde::de::SeqAccess<'de>,
        {
            while seq.next_element::<serde::de::IgnoredAny>()?.is_some() {}
            Ok(None)
        }

        fn visit_map<A>(self, mut map: A) -> Result<Self::Value, A::Error>
        where
            A: serde::de::MapAccess<'de>,
        {
            while map
                .next_entry::<serde::de::IgnoredAny, serde::de::IgnoredAny>()?
                .is_some()
            {}
            Ok(None)
        }
    }

    deserializer.deserialize_option(LenientEpochVisitor)
}

/// Deserializes either a JSON string array (`["a", "b"]`) or a JSON-encoded string (`"[\"a\",\"b\"]"`).
pub(crate) fn de_string_vec_or_json_str<'de, D>(deserializer: D) -> Result<Vec<String>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum ArrayOrEncoded {
        Vec(Vec<String>),
        Encoded(String),
    }

    match Option::<ArrayOrEncoded>::deserialize(deserializer)? {
        None => Ok(Vec::new()),
        Some(ArrayOrEncoded::Vec(v)) => Ok(v),
        Some(ArrayOrEncoded::Encoded(s)) => {
            let trimmed = s.trim();
            if trimmed.is_empty() {
                Ok(Vec::new())
            } else {
                serde_json::from_str::<Vec<String>>(trimmed).map_err(serde::de::Error::custom)
            }
        }
    }
}

/// Deserializes an optional decimal string or number into a string representation for exact fixed-point parsing.
pub(crate) fn de_opt_decimal_as_string<'de, D>(deserializer: D) -> Result<Option<String>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum DecimalVal {
        Text(String),
        Num(serde_json::Number),
    }

    match Option::<DecimalVal>::deserialize(deserializer)? {
        None => Ok(None),
        Some(DecimalVal::Text(s)) => {
            let t = s.trim();
            Ok((!t.is_empty()).then(|| t.to_string()))
        }
        Some(DecimalVal::Num(n)) => Ok(Some(n.to_string())),
    }
}
