import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { colors, radius, spacing, TOUCH } from '../theme';
import { Job } from '../types';

type Props = {
  job: Job;
  applied: boolean;
  onApply: (job: Job) => void;
};

// Real backend job cards don't always carry area/distance (chat's
// search_jobs results only give a city) — join whatever's present
// rather than assuming both.
function locationLine(job: Job): string {
  const place = [job.area, job.city].filter(Boolean).join('، ');
  return job.distanceKm !== undefined ? `${place} · ${job.distanceKm} کلومیٹر` : place;
}

export default function JobCard({ job, applied, onApply }: Props) {
  return (
    <View style={styles.card}>
      <Text style={styles.title}>{job.titleUrdu}</Text>
      <Text style={styles.meta}>📍 {locationLine(job)}</Text>
      <Text style={styles.salary}>💰 {job.salaryLabel}</Text>
      {job.employerRating !== undefined ? (
        <Text style={styles.meta}>
          ⭐ آجر کی ریٹنگ: {job.employerRating} / 5
          {job.employerReviewCount !== undefined ? ` (${job.employerReviewCount} تبصرے)` : ''}
        </Text>
      ) : null}
      {job.matchReason ? <Text style={styles.meta}>🎯 {job.matchReason}</Text> : null}

      <TouchableOpacity
        style={[styles.button, applied && styles.buttonDone]}
        onPress={() => onApply(job)}
        disabled={applied}
        accessibilityRole="button"
        accessibilityLabel={applied ? 'درخواست بھیج دی گئی' : 'اپلائی کریں'}
      >
        <Text style={styles.buttonText}>{applied ? '✓ درخواست بھیج دی' : 'اپلائی کریں'}</Text>
      </TouchableOpacity>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.white,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    padding: spacing.lg,
    marginBottom: spacing.sm,
  },
  title: {
    fontSize: 17,
    fontWeight: '700',
    color: colors.tealDeep,
    textAlign: 'right',
    marginBottom: spacing.xs,
  },
  meta: {
    fontSize: 13,
    color: colors.muted,
    textAlign: 'right',
    marginBottom: 2,
  },
  salary: {
    fontSize: 15,
    fontWeight: '700',
    color: colors.amber,
    textAlign: 'right',
    marginBottom: 2,
  },
  button: {
    marginTop: spacing.md,
    minHeight: TOUCH,
    borderRadius: radius.sm,
    backgroundColor: colors.teal,
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonDone: {
    backgroundColor: colors.muted,
  },
  buttonText: {
    color: colors.white,
    fontSize: 16,
    fontWeight: '700',
  },
});
