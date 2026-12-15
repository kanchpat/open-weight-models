#!/usr/bin/env bash
# Production In-VPC Blueprint for Part 5:
#   Private VPC + Compute Network Attachment (Agent Engine PSC Interface)
#   + Regional PSC Endpoint for Model Armor + VPC Service Controls Perimeter
#   + Immutable Artifact Registry @sha256 Digest Pinning
#
# Defaults to DRY-RUN mode so you can inspect every command safely first.
# Run with `--apply` once your Organization Policy / Network Admin has approved:
#   export GOOGLE_CLOUD_PROJECT="your-project-id"
#   export GCP_PROJECT_NUMBER="123456789012"
#   export ACCESS_POLICY_ID="9876543210"   # Required for VPC-SC perimeter step
#   ./infra/setup_vpc_sc_psc.sh --apply

set -euo pipefail

MODE="dry-run"
if [[ "${1:-}" == "--apply" ]]; then
  MODE="apply"
elif [[ "${1:-}" != "" && "${1:-}" != "--dry-run" ]]; then
  echo "Usage: $0 [--dry-run | --apply]" >&2
  exit 2
fi

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-YOUR_PROJECT_ID}"
PROJECT_NUMBER="${GCP_PROJECT_NUMBER:-YOUR_PROJECT_NUMBER}"
REGION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
VPC_NAME="${VPC_NAME:-sovereign-ai-vpc}"
SUBNET_NAME="${SUBNET_NAME:-sovereign-ai-subnet}"
SUBNET_CIDR="${SUBNET_CIDR:-10.42.0.0/24}"
ATTACHMENT_NAME="${ATTACHMENT_NAME:-agent-engine-psc-attach}"
PERIMETER_NAME="${PERIMETER_NAME:-sovereign_ai_perimeter}"
ACCESS_POLICY_ID="${ACCESS_POLICY_ID:-YOUR_ACCESS_POLICY_ID}"
PSC_IP_NAME="${PSC_IP_NAME:-psc-google-apis-ip}"
PSC_FWD_RULE="${PSC_FWD_RULE:-psc-google-apis-fwd}"
AR_IMAGE_TAG="${AR_IMAGE_TAG:-us-docker.pkg.dev/vertex-ai/vertex-vision-model-garden-dockers/pytorch-vllm-serve:gemma4}"

run_cmd() {
  if [[ "$MODE" == "dry-run" ]]; then
    printf '[dry-run] %s\n' "$*"
  else
    printf '[apply]   %s\n' "$*"
    "$@"
  fi
}

echo "=== Part 5 Production In-VPC Sovereign Blueprint (mode=${MODE}) ==="
echo "Project: ${PROJECT_ID} | Region: ${REGION} | VPC: ${VPC_NAME}"
echo

echo "--- 1/5 Enable required APIs ---"
run_cmd gcloud services enable \
  aiplatform.googleapis.com \
  compute.googleapis.com \
  modelarmor.googleapis.com \
  dlp.googleapis.com \
  artifactregistry.googleapis.com \
  accesscontextmanager.googleapis.com \
  dns.googleapis.com \
  --project="${PROJECT_ID}"

echo
echo "--- 2/5 Create isolated VPC + Subnet with Private Google Access ---"
run_cmd gcloud compute networks create "${VPC_NAME}" \
  --project="${PROJECT_ID}" \
  --subnet-mode=custom

run_cmd gcloud compute networks subnets create "${SUBNET_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --network="${VPC_NAME}" \
  --range="${SUBNET_CIDR}" \
  --enable-private-ip-google-access

echo
echo "--- 3/5 Create Compute Network Attachment for Vertex AI Agent Engine PSC Interface ---"
# Pass the resulting URI into `psc_interface_config.network_attachment` when deploying AdkApp:
#   projects/${PROJECT_ID}/regions/${REGION}/networkAttachments/${ATTACHMENT_NAME}
run_cmd gcloud compute network-attachments create "${ATTACHMENT_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --connection-preference=ACCEPT_AUTOMATIC \
  --subnets="${SUBNET_NAME}"

echo
echo "--- 4/5 Create Private Service Connect endpoint for Google APIs (incl. regional Model Armor) ---"
# Routes Vertex AI, Model Armor (modelarmor.<region>.rep.googleapis.com), and DLP privately over VPC-SC.
run_cmd gcloud compute addresses create "${PSC_IP_NAME}" \
  --project="${PROJECT_ID}" \
  --global \
  --purpose=PRIVATE_SERVICE_CONNECT \
  --addresses=10.42.255.10 \
  --network="${VPC_NAME}"

run_cmd gcloud compute forwarding-rules create "${PSC_FWD_RULE}" \
  --project="${PROJECT_ID}" \
  --global \
  --network="${VPC_NAME}" \
  --address="${PSC_IP_NAME}" \
  --target-google-apis-bundle=vpc-sc

echo
echo "--- 5/5 Create VPC Service Controls Perimeter (requires Org Access Policy admin) ---"
run_cmd gcloud access-context-manager perimeters create "${PERIMETER_NAME}" \
  --policy="${ACCESS_POLICY_ID}" \
  --title="Sovereign Open-Weight AI Perimeter" \
  --resources="projects/${PROJECT_NUMBER}" \
  --restricted-services="aiplatform.googleapis.com,modelarmor.googleapis.com,dlp.googleapis.com,storage.googleapis.com,artifactregistry.googleapis.com" \
  --enable-vpc-accessible-services \
  --vpc-allowed-services="RESTRICTED-SERVICES"

echo
echo "--- Supply-Chain Tip: Resolve immutable @sha256 container digest (never deploy :latest) ---"
echo "gcloud artifacts docker images describe ${AR_IMAGE_TAG} --format='value(image_summary.fully_qualified_digest)'"
