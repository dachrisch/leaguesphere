/**
 * Validation rule family: metadata.
 *
 * Moved verbatim from useFlowValidation.ts (N4).
 */

import type {
  FlowValidationError,
  FlowValidationWarning,
  GamedayMetadata,
} from '../../types/flowchart';

/**
 * Check for mandatory metadata (Name, Date, Start Time).
 */
export function checkMandatoryMetadata(metadata?: GamedayMetadata): FlowValidationError[] {
  const errors: FlowValidationError[] = [];
  if (!metadata) return [];

  if (!metadata.name || !metadata.name.trim()) {
    errors.push({
      id: 'metadata_name_missing',
      type: 'incomplete_game_inputs',
      message: 'Gameday Name is mandatory',
      messageKey: 'metadataNameMissing',
      affectedNodes: ['metadata-gamedayName'],
    });
  }

  if (!metadata.date) {
    errors.push({
      id: 'metadata_date_missing',
      type: 'incomplete_game_inputs',
      message: 'Gameday Date is mandatory',
      messageKey: 'metadataDateMissing',
      affectedNodes: ['metadata-gamedayDate'],
    });
  }

  if (!metadata.start) {
    errors.push({
      id: 'metadata_start_missing',
      type: 'incomplete_game_inputs',
      message: 'Gameday Start Time is mandatory',
      messageKey: 'metadataStartMissing',
      affectedNodes: ['metadata-gamedayStart'],
    });
  }

  if (!metadata.season || metadata.season === 0) {
    errors.push({
      id: 'metadata_season_missing',
      type: 'incomplete_game_inputs',
      message: 'Season is mandatory',
      messageKey: 'metadataSeasonMissing',
      affectedNodes: ['metadata-gamedaySeason'],
    });
  }

  if (!metadata.league || metadata.league === 0) {
    errors.push({
      id: 'metadata_league_missing',
      type: 'incomplete_game_inputs',
      message: 'League is mandatory',
      messageKey: 'metadataLeagueMissing',
      affectedNodes: ['metadata-gamedayLeague'],
    });
  }

  return errors;
}

/**
 * Check for additional metadata warnings (Venue, Past Date).
 */
export function checkMetadataWarnings(metadata?: GamedayMetadata): FlowValidationWarning[] {
  const warnings: FlowValidationWarning[] = [];
  if (!metadata) return [];

  if (!metadata.address || !metadata.address.trim()) {
    warnings.push({
      id: 'metadata_venue_missing',
      type: 'unassigned_field',
      message: 'Gameday Venue is missing',
      messageKey: 'metadataVenueMissing',
      affectedNodes: ['metadata-gamedayVenue'],
    });
  }

  if (metadata.date) {
    const now = new Date();
    // Manually construct YYYY-MM-DD in LOCAL time to match user input
    const year = now.getFullYear();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    const todayStr = `${year}-${month}-${day}`;
    
    if (metadata.date < todayStr) {
      warnings.push({
        id: 'metadata_date_in_past',
        type: 'stage_time_conflict',
        message: 'Gameday date is in the past',
        messageKey: 'metadataDateInPast',
        affectedNodes: ['metadata-gamedayDate'],
      });
    }
  }

  return warnings;
}
