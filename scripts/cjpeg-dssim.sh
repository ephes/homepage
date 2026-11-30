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
export LANG=C LC_NUMERIC=C LC_COLLATE=C

# Check for proper input parameters
# Filename and selected JPEG compressor should both be set
if [ -z $1 ] || [ -z $2 ]; then
	echo "Please select a JPEG compression method and input JPEG"
elif [ -n $1 ] && [ -n $2 ]; then
	JPEG_COMPRESSION_SELECTION="$1"
	INPUTFILE="$2"
else
	exit 1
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

# Initial JPEG quality and summand/subtrahend settings to start from
INITIAL_JPEG_QUALITY="80"
JPEG_QUALITY_SUMMAND_SUBTRAHEND="20"

# The dissimilarity range in which we accept a recompressed JPEG image
DSSIM_LOWER_BOUND="0.014250"
DSSIM_UPPER_BOUND="0.016500"

# How should the output image name be amended - Leave empty to overwrite
OUTPUTFILESUFFIX="_cjpeg_dssim"



###############################################################################
# MAIN PROGRAM
###############################################################################

cleanup_reference () {
	rm -f -- "$REFERENCE_PNG"
	rmdir -- "$REFERENCE_DIR"
}

main () {
	define_encoder_toolbelt
	REFERENCE_DIR=$(mktemp -d -- "${TMPDIR:-/tmp}/cjpeg-dssim.XXXXXXXX") || return 1
	REFERENCE_PNG=$REFERENCE_DIR/reference.png
	trap cleanup_reference EXIT
	trap 'exit 129' HUP
	trap 'exit 130' INT
	trap 'exit 143' TERM
	convert "$INPUTFILE" "png:$REFERENCE_PNG" || return 1
	local -i __current_jpeg_quality=$(optimize_quality_level ${INITIAL_JPEG_QUALITY} ${JPEG_QUALITY_SUMMAND_SUBTRAHEND})
	$(eval ${JPEG_COMPRESSION_COMMAND} > "${CLEANPATH}${CLEANFILENAME##*/}${OUTPUTFILESUFFIX}".${FILEEXTENSION});
}



###############################################################################
# FUNCTIONS
###############################################################################

function define_encoder_toolbelt () {
	# Define our toolbelt of JPEG compression commands and make them selectable from the CLI
	case ${JPEG_COMPRESSION_SELECTION} in
		"jpegoptim") JPEG_COMPRESSION_COMMAND="jpegoptim -q -p -f --max=\${__current_jpeg_quality} --strip-all --all-progressive --stdout \${INPUTFILE}";;
		"mozjpeg") JPEG_COMPRESSION_COMMAND="mozjpeg -quality \${__current_jpeg_quality} \${INPUTFILE}";;
	   *) echo "Supported JPEG compression methods: jpegoptim | mozjpeg"; exit 1;;
	esac
}

function optimize_quality_level () {
	local quality=$1 step=$2
	local trial score decision direction distance better best_quality best_distance=
	for (( trial=0; trial<7; trial++ )); do
		score=$(calculate_dissimilarity "$quality")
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
			printf '%s\n' "$quality"
			return
		fi
		if (( better )); then
			best_quality=$quality
			best_distance=$distance
		fi

		(( step = step > 1 ? step / 2 : 1 ))
		(( quality += direction * step ))
		(( quality = quality < 1 ? 1 : quality > 100 ? 100 : quality ))
	done
	printf '%s\n' "$best_quality"
}

function calculate_dissimilarity () {
	local __current_jpeg_quality=$1
	eval ${JPEG_COMPRESSION_COMMAND} | convert - png:- | dssim "$REFERENCE_PNG" /dev/stdin | awk '{print $1}'
}

main
