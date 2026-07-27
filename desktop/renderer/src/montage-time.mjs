function formatSeconds(millisecondsWithinMinute) {
  const seconds = (millisecondsWithinMinute / 1000)
    .toFixed(3)
    .replace(/\.?0+$/, "");
  return seconds.replace(".", ",");
}


export function timeFieldsToMilliseconds(minutesValue, secondsValue) {
  const minutesText = String(minutesValue).trim();
  const secondsText = String(secondsValue).trim();
  if (!/^\d+$/.test(minutesText) || !/^\d+(?:[.,]\d{1,3})?$/.test(secondsText)) {
    return Number.NaN;
  }

  const minutes = Number(minutesText);
  const seconds = Number(secondsText.replace(",", "."));
  if (!Number.isSafeInteger(minutes) || seconds < 0 || seconds >= 60) {
    return Number.NaN;
  }

  return Math.round((minutes * 60 + seconds) * 1000);
}


export function millisecondsToTimeFields(milliseconds) {
  const safeMilliseconds = Math.max(0, Math.round(Number(milliseconds) || 0));
  const minutes = Math.floor(safeMilliseconds / 60_000);
  const remainder = safeMilliseconds % 60_000;
  return {
    minutes: String(minutes),
    seconds: formatSeconds(remainder)
  };
}


export function formatHumanTime(milliseconds) {
  const fields = millisecondsToTimeFields(milliseconds);
  return `${fields.minutes} dk ${fields.seconds} sn`;
}
