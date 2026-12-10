#!/usr/bin/env bash



###############################################################################
#
# Intro:
# 	Automatically find the ideal JPEG quality setting for a JPEG image by
#	calculating the output images dissimilarity from the input JPEG. This
# 	frees us from having to rely on the unstandardized quality integer.
#
# Installation instructions:
#	Place this script anywhere in your $PATH. Requires Bash >= 4.x
#
# Required tools:
#	* ImageMagick >= v.6
#	* dssim - https://github.com/pornel/dssim
#	* jpegoptim - https://github.com/tjko/jpegoptim
#	* mozjpeg - https://github.com/mozilla/mozjpeg
#
# CLI usage example:
# 	cjpeg-dssim jpegoptim /path/to/input-image.jpg
#
# Supported encoders:
#	* jpegoptim
#	* mozjpeg
#
###############################################################################



###############################################################################
# SANITY CHECKS
###############################################################################

# Set locales to C (raw uninterpreted byte sequence) to avoid illegal byte sequence errors and invalid number errors
export LC_ALL=C
set -o pipefail

if (( $# != 2 )); then
	printf '%s\n' 'Please select a JPEG compression method and input JPEG' >&2
	exit 1
fi
JPEG_COMPRESSION_SELECTION=$1
INPUTFILE=$2
if [[ $INPUTFILE == -* ]]; then
	INPUTFILE=./$INPUTFILE
fi

# Path and filename retrieval to save the output image
CLEANFILENAME=${INPUTFILE%.jp*g}
FILEEXTENSION=${INPUTFILE##*.}
CLEANPATH="${INPUTFILE%/*}"
# If the JPEG is in the same direcctory, empty the path variable
# Or if it is set, make sure the path has a trailing slash
if [ "$CLEANPATH" == "$INPUTFILE" ]; then
	CLEANPATH=""
else
	CLEANPATH="$CLEANPATH/"
fi



###############################################################################
# CONFIGURABLE RUNTIME VARIABLES
###############################################################################

# First JPEG quality to measure
INITIAL_JPEG_QUALITY="80"

# The dissimilarity range in which we accept a recompressed JPEG image
DSSIM_LOWER_BOUND="0.014250"
DSSIM_UPPER_BOUND="0.016500"

# How should the output image name be amended - Leave empty to overwrite
OUTPUTFILESUFFIX="_cjpeg_dssim"



###############################################################################
# MAIN PROGRAM
###############################################################################

cleanup () {
	if [[ -n $OUTPUT_STAGE_DIR ]]; then
		rm -f -- "$OUTPUT_STAGE"
		rmdir -- "$OUTPUT_STAGE_DIR"
	fi
	rm -f -- "$REFERENCE_PNG" "$TRIAL_JPEG" "$BEST_JPEG"
	rmdir -- "$REFERENCE_DIR"
}

main () {
	case $JPEG_COMPRESSION_SELECTION in
		jpegoptim|mozjpeg) ;;
		*) printf '%s\n' 'Supported JPEG compression methods: jpegoptim | mozjpeg' >&2; return 1;;
	esac

	OUTPUT_STAGE_DIR=
	OUTPUT_STAGE=
	REFERENCE_DIR=$(mktemp -d -- "${TMPDIR:-/tmp}/cjpeg-dssim.XXXXXXXX") || return 1
	REFERENCE_PNG=$REFERENCE_DIR/reference.png
	TRIAL_JPEG=$REFERENCE_DIR/trial.jpg
	BEST_JPEG=$REFERENCE_DIR/best.jpg
	trap cleanup EXIT
	trap 'exit 129' HUP
	trap 'exit 130' INT
	trap 'exit 143' TERM
	if ! convert "$INPUTFILE" "png:$REFERENCE_PNG" || [[ ! -s $REFERENCE_PNG ]]; then
		printf '%s\n' 'Could not decode JPEG reference' >&2
		return 1
	fi
	optimize_quality_level "$INITIAL_JPEG_QUALITY" || return 1
	rm -f -- "$TRIAL_JPEG" || return 1
	publish_jpeg
}

encode_jpeg () {
	local quality=$1
	case $JPEG_COMPRESSION_SELECTION in
		jpegoptim) jpegoptim -q -p -f --max="$quality" --strip-all --all-progressive --stdout "$INPUTFILE";;
		mozjpeg) mozjpeg -quality "$quality" "$INPUTFILE";;
	esac
}

publish_jpeg () {
	local mode
	local destination="${CLEANPATH:-./}${CLEANFILENAME##*/}${OUTPUTFILESUFFIX}.${FILEEXTENSION}"
	if [[ -L $destination ]]; then
		destination=$(realpath -- "$destination") || return 1
	fi
	if [[ -e $destination ]] && [[ ! -f $destination || ! -w $destination ]]; then
		printf '%s\n' 'JPEG destination is not a writable regular file' >&2
		return 1
	fi
	OUTPUT_STAGE_DIR=$(mktemp -d -- "${destination%/*}/.cjpeg-dssim.XXXXXXXX") || return 1
	OUTPUT_STAGE=$OUTPUT_STAGE_DIR/output.jpg
	# Copy into a new file: it takes the destination directory's defaults, not the temporary file's metadata.
	cat -- "$BEST_JPEG" > "$OUTPUT_STAGE" || return 1
	if [[ ! -s $OUTPUT_STAGE ]] || ! convert -regard-warnings "jpeg:$OUTPUT_STAGE" null:; then
		printf '%s\n' 'Encoder did not produce a valid JPEG' >&2
		return 1
	fi
	if [[ -f $destination ]]; then
		mode=$(stat -c '%a' -- "$destination" 2>/dev/null || stat -f '%Lp' -- "$destination") || return 1
		chmod -- "$mode" "$OUTPUT_STAGE" || return 1
	fi
	mv -f -- "$OUTPUT_STAGE" "$destination"
}

function optimize_quality_level () {
	local quality=$1 low=1 high=100
	local trial score decision direction distance better best_distance=
	for (( trial=0; trial<7; trial++ )); do
		if ! encode_jpeg "$quality" > "$TRIAL_JPEG" || ! score=$(calculate_dissimilarity < "$TRIAL_JPEG"); then
			printf 'Could not measure a valid DSSIM score at quality %s\n' "$quality" >&2
			return 1
		fi
		decision=$(awk -v score="$score" -v lower="$DSSIM_LOWER_BOUND" -v upper="$DSSIM_UPPER_BOUND" \
			-v best="$best_distance" 'BEGIN {
				if (score + 0 >= lower && score + 0 < upper) {
					print "accept"
				} else {
					direction = score + 0 < lower ? -1 : 1
					distance = direction < 0 ? lower - score : score - upper
					printf "%d %.17g %d\n", direction, distance, (best == "" || distance < best + 0)
				}
			}') || return 1
		read -r direction distance better <<< "$decision"
		if [[ $direction == accept ]]; then
			mv -f -- "$TRIAL_JPEG" "$BEST_JPEG"
			return
		fi
		if (( better )); then
			mv -f -- "$TRIAL_JPEG" "$BEST_JPEG" || return 1
			best_distance=$distance
		fi

		if (( direction < 0 )); then
			high=$((quality - 1))
		else
			low=$((quality + 1))
		fi
		if (( low > high )); then
			break
		fi
		# With five trials after the second probe, bisection can cover
		# 31 qualities on each side. Keep all of 49..79 reachable.
		if (( trial == 0 && low == 1 && high == 79 )); then
			quality=48
		else
			# Round toward the direction of travel for even-sized ranges.
			quality=$(((low + high + (direction > 0)) / 2))
		fi
	done
	return 0
}

function calculate_dissimilarity () {
	convert -regard-warnings - png:- | dssim "$REFERENCE_PNG" /dev/stdin |
		awk '
			NF {
				count++
				score = $1
			}
			END {
				if (count != 1 || score !~ /^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]+)?$/)
					exit 1
				if (score + 0 < 0 || tolower(sprintf("%g", score + 0)) ~ /inf|nan/)
					exit 1
				print score
			}'
}

main
